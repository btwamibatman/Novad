import io
from pathlib import Path
import zipfile

from app.core.config import settings
from app.services.documents.tools import DocumentToolError
from tests.helpers.pdf import make_pdf_with_text

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _docx_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
    return buffer.getvalue()


def test_docx_upload_is_converted_to_pdf(client, analysis_runner, monkeypatch):
    calls = []

    def fake_word_to_pdf(source: Path, destination: Path, progress=None):
        calls.append(source.suffix)
        destination.write_bytes(make_pdf_with_text("Supply contract converted from Word for the lawyer."))
        return {}

    monkeypatch.setattr("app.services.documents.tools.word_to_pdf", fake_word_to_pdf)
    response = client.post("/api/documents/upload", files={"file": ("Договор.docx", _docx_bytes(), DOCX_TYPE)})

    assert response.status_code == 201, response.text
    data = response.json()
    assert data["filename"] == "Договор.pdf"
    assert data["content_type"] == "application/pdf"
    assert calls == [".docx"]
    stored = list(Path(settings.storage_dir).iterdir())
    assert [p.suffix for p in stored] == [".pdf"]  # the original .docx is not kept


def test_docx_extension_with_other_content_is_rejected(client):
    response = client.post("/api/documents/upload", files={"file": ("x.docx", b"PK\x03\x04garbage", DOCX_TYPE)})

    assert response.status_code == 415
    assert response.json()["detail"] == "Uploaded file content is not a DOCX document"
    assert list(Path(settings.storage_dir).iterdir()) == []


def test_docx_without_libreoffice_gives_clear_error(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise DocumentToolError("LibreOffice is unavailable")

    monkeypatch.setattr("app.services.documents.tools.word_to_pdf", unavailable)
    response = client.post("/api/documents/upload", files={"file": ("x.docx", _docx_bytes(), DOCX_TYPE)})

    assert response.status_code == 415
    assert "LibreOffice" in response.json()["detail"]
    assert list(Path(settings.storage_dir).iterdir()) == []
