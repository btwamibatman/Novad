from __future__ import annotations

from pathlib import Path
import time
import unicodedata
from uuid import uuid4
import zipfile

from fastapi import HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import settings

DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CONTENT_TYPES_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".docx": DOCX_CONTENT_TYPE,
}
UPLOAD_CHUNK_SIZE = 1024 * 1024
REMOVE_RETRIES = 10
REMOVE_BACKOFF_SECONDS = 0.01


def _is_docx(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return "word/document.xml" in archive.namelist()
    except (zipfile.BadZipFile, OSError):
        return False


def _convert_docx(source: Path, destination: Path) -> None:
    """Word -> PDF with LibreOffice; the rest of the pipeline (OCR, chunks, review) only knows PDF."""
    from app.services.documents.tools import DocumentToolError, word_to_pdf

    try:
        word_to_pdf(source, destination)
    except DocumentToolError as error:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Could not convert DOCX to PDF. Install LibreOffice or upload a PDF.",
        ) from error


def validate_pdf(stored_file_path: Path) -> None:
    try:
        reader = PdfReader(str(stored_file_path))
        if reader.is_encrypted:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password-protected PDF files are not supported",
            )
        page_count = len(reader.pages)
    except HTTPException:
        raise
    except (PdfReadError, OSError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Uploaded file is not a valid PDF",
        ) from error

    if page_count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PDF must contain at least one page",
        )
    if page_count > settings.max_pdf_pages:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"PDF exceeds the {settings.max_pdf_pages}-page limit",
        )


def clean_filename(filename: str | None) -> str:
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename is required")
    clean_name = filename.replace("\\", "/").split("/")[-1].strip()
    if not clean_name or clean_name in {".", ".."}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")
    if any(unicodedata.category(character) == "Cc" for character in clean_name):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")
    if len(clean_name) <= 255:
        return clean_name

    extension = Path(clean_name).suffix
    if extension and len(extension) < 255:
        return f"{clean_name[: 255 - len(extension)]}{extension}"
    return clean_name[:255]


def resolve_content_type(filename: str, content_type: str | None) -> str:
    extension = Path(filename).suffix.lower()
    expected_type = CONTENT_TYPES_BY_EXTENSION.get(extension)
    if expected_type is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF and DOCX files are supported",
        )
    normalized_type = (
        "" if content_type is None else content_type.split(";")[0].strip().lower()
    )
    if normalized_type in {"", "application/octet-stream", expected_type}:
        return expected_type
    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail="File extension and content type do not match",
    )


async def save_upload(file: UploadFile) -> tuple[str, str, str, str, int]:
    filename = clean_filename(file.filename)
    content_type = resolve_content_type(filename, file.content_type)

    upload_dir = Path(settings.storage_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{uuid4()}{Path(filename).suffix.lower()}"
    stored_file_path = upload_dir / stored_filename
    size_bytes = 0
    first_bytes = bytearray()
    try:
        with stored_file_path.open("wb") as stored_file:
            while chunk := await file.read(UPLOAD_CHUNK_SIZE):
                size_bytes += len(chunk)
                if size_bytes > settings.max_upload_size_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="File is too large",
                    )
                if len(first_bytes) < 1024:
                    first_bytes.extend(chunk[: 1024 - len(first_bytes)])
                stored_file.write(chunk)

        if size_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty",
            )
        if content_type == DOCX_CONTENT_TYPE:
            if not first_bytes.startswith(b"PK\x03\x04") or not _is_docx(stored_file_path):
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="Uploaded file content is not a DOCX document",
                )
            docx_path = stored_file_path
            stored_filename = f"{Path(stored_filename).stem}.pdf"
            stored_file_path = upload_dir / stored_filename
            try:
                await run_in_threadpool(_convert_docx, docx_path, stored_file_path)
            finally:
                docx_path.unlink(missing_ok=True)
            # the stored document is the PDF; keep the user's name recognisable
            filename = f"{Path(filename).stem}.pdf"
            content_type = "application/pdf"
            size_bytes = stored_file_path.stat().st_size
        elif not first_bytes.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Uploaded file content is not a PDF",
            )
        validate_pdf(stored_file_path)
    except Exception:
        stored_file_path.unlink(missing_ok=True)
        raise

    return filename, stored_filename, str(stored_file_path.resolve()), content_type, size_bytes


def resolve_stored_path(stored_path: str) -> Path:
    path = Path(stored_path)
    storage_dir = Path(settings.storage_dir)
    if path.is_absolute():
        candidate = path
    else:
        try:
            path.relative_to(storage_dir)
        except ValueError:
            candidate = storage_dir / path
        else:
            candidate = path

    storage_root = storage_dir.resolve()
    try:
        candidate.resolve().relative_to(storage_root)
    except ValueError as error:
        raise ValueError(
            "Stored path must stay within the configured storage directory"
        ) from error
    return candidate


def remove_stored_file(stored_path: str) -> None:
    path = resolve_stored_path(stored_path)
    if not path.is_file():
        return
    # On Windows NTFS a concurrent unlink (another request, the worker, cleanup) can leave the
    # file delete-pending: our unlink then raises WinError 5 until the other handle closes.
    # Retry with backoff (~0.5 s in total); a file that is really locked still raises.
    for attempt in range(REMOVE_RETRIES):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if not path.exists():
                return
            if attempt == REMOVE_RETRIES - 1:
                raise
            time.sleep(REMOVE_BACKOFF_SECONDS * (attempt + 1))
