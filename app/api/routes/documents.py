import re

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_session, get_document_or_404
from app.core.config import settings
from app.core.database import get_db
from app.crud import document as document_crud
from app.models.document import Document
from app.models._utils import utc_now
from app.models.session import UserSession
from app.schemas.ai_chat import AIChatRequest, AIChatResponse
from app.schemas.contract_review import ContractReview, ReviewFinding
from app.schemas.viewer import DocumentPages, DocumentPageText, LocateQuoteRequest, LocateQuoteResponse
from app.schemas.document import (
    DocumentLayoutReviewRequest,
    MAX_TAG_LENGTH,
    MAX_TAGS,
    DocumentRead,
    DocumentReviewRequest,
    DocumentSearchHit,
    DocumentSummaryRequest,
    DocumentUpdate,
)
from app.services.ai import content_review as ai_content_review
from app.services.ai import summary as ai_summary
from app.services.file_storage import remove_stored_file, resolve_stored_path, save_upload
from app.services.rate_limit import enforce_rate_limit
from app.services.ai import layout_review as ai_layout_review
from app.services.ai.jobs import AIAnalysisJobError, AIAnalysisJobsActive
from app.services.ai.provider import AIProviderError, AIProviderNotConfigured
from app.services.analysis_jobs import enqueue_analysis
from app.services.pii_masking import (
    PIIMaskingError,
    PIIMaskingSession,
    PIIMaskingUnavailable,
)
from app.services.documents.chunks import (
    format_chunks_for_context,
)

router = APIRouter()


def require_external_text_consent(consent: bool) -> None:
    if settings.ai_provider.strip().lower() != "ollama" and not consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit consent to external text processing is required",
        )


@router.post("/upload", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    await enforce_rate_limit(f"user:{current_session.user_id}", "upload", limit=30)
    filename, stored_filename, stored_path, content_type, size_bytes = await save_upload(file)
    used_bytes = document_crud.get_user_storage_bytes(db, current_session.user_id)
    if used_bytes + size_bytes > settings.session_storage_quota_bytes:
        remove_stored_file(stored_path)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={
                "message": "Session storage quota exceeded",
                "used_bytes": used_bytes,
                "quota_bytes": settings.session_storage_quota_bytes,
                "remaining_bytes": max(settings.session_storage_quota_bytes - used_bytes, 0),
            },
        )
    try:
        document = document_crud.create_document(
            db,
            user_id=current_session.user_id,
            session_id=current_session.id,
            filename=filename,
            stored_filename=stored_filename,
            stored_path=stored_path,
            content_type=content_type,
            size_bytes=size_bytes,
        )
        return enqueue_analysis(db, document)
    except Exception:
        db.rollback()
        remove_stored_file(stored_path)
        raise


@router.get("", response_model=list[DocumentRead])
def read_documents(
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> list[Document]:
    return document_crud.get_documents(db, current_session.user_id)


_SEARCH_LIMIT = 50


def _snippet(text: str, start: int, length: int, around: int = 70) -> str:
    left = max(0, start - around)
    right = min(len(text), start + length + around)
    piece = re.sub(r"\s+", " ", text[left:right]).strip()
    return ("…" if left > 0 else "") + piece + ("…" if right < len(text) else "")


@router.get("/search", response_model=list[DocumentSearchHit])
def search_documents(
    q: str = Query(min_length=2, max_length=200),
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> list[DocumentSearchHit]:
    """Full-text search in the extracted text of the user's documents, case-insensitive.

    Matching is done in Python with casefold: SQLite LIKE ignores case only for ASCII,
    and Cyrillic and Kazakh text is the main case here.
    """
    query = re.sub(r"\s+", " ", q).strip().casefold()
    if len(query) < 2:
        return []
    rows = db.execute(
        select(Document.id, Document.filename, Document.extracted_text)
        .where(Document.user_id == current_session.user_id, Document.status == "processed")
        .order_by(Document.id.desc())
    ).all()
    hits: list[DocumentSearchHit] = []
    for document_id, filename, text in rows:
        flat = re.sub(r"\s+", " ", text or "")
        folded = flat.casefold()
        position = folded.find(query)
        if position < 0:
            continue
        hits.append(
            DocumentSearchHit(
                document_id=document_id,
                filename=filename,
                snippet=_snippet(flat, position, len(query)),
                match_count=folded.count(query),
            )
        )
    hits.sort(key=lambda hit: hit.match_count, reverse=True)
    return hits[:_SEARCH_LIMIT]


def _clean_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        value = re.sub(r"\s+", " ", tag).strip().lstrip("#")[:MAX_TAG_LENGTH].strip()
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            cleaned.append(value)
    if len(cleaned) > MAX_TAGS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"At most {MAX_TAGS} tags per document",
        )
    return cleaned


@router.patch("/{document_id}", response_model=DocumentRead)
def update_document(
    document_id: int,
    payload: DocumentUpdate,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    if payload.filename is not None:
        name = re.sub(r"[\\/\x00-\x1f]", "_", payload.filename).strip()
        if not name:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="File name is empty")
        db_document.filename = name
    if payload.tags is not None:
        db_document.tags = _clean_tags(payload.tags)
    db.commit()
    db.refresh(db_document)
    return db_document


@router.get("/{document_id}", response_model=DocumentRead)
def read_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    return get_document_or_404(db, document_id, current_session.user_id)


@router.post(
    "/{document_id}/analyze",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def analyze_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    return enqueue_analysis(db, db_document)


@router.post("/{document_id}/summarize", response_model=DocumentRead)
async def summarize_document(
    document_id: int,
    payload: DocumentSummaryRequest | None = None,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    await enforce_rate_limit(f"user:{current_session.user_id}", "summarize", limit=5)
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    if db_document.status != "processed" or not db_document.extracted_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document must be analyzed first",
        )

    require_external_text_consent(payload is not None and payload.consent_to_external_processing)
    chunks = document_crud.get_document_chunks(db, db_document.id)
    chunk_texts = (
        [format_chunks_for_context([chunk]) for chunk in chunks]
        or [
            "[document, extraction="
            f"unknown, quality={db_document.extraction_quality}, confidence=n/a, "
            "uncertain_regions=0]\n"
            f"{db_document.extracted_text}"
        ]
    )
    privacy = PIIMaskingSession()
    try:
        masked_chunk_texts = [privacy.mask(text) for text in chunk_texts]
        summary, model_name = await run_in_threadpool(
            ai_summary.summarize_chunks,
            masked_chunk_texts,
            db_document.extraction_quality,
        )
        summary = privacy.restore(summary)
    except PIIMaskingUnavailable as error:
        document_crud.update_document_summary(
            db,
            db_document,
            ai_summary="",
            ai_model=None,
            ai_error=str(error),
            ai_summary_meta={},
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except PIIMaskingError as error:
        document_crud.update_document_summary(
            db,
            db_document,
            ai_summary="",
            ai_model=None,
            ai_error=str(error),
            ai_summary_meta={},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI summary privacy processing failed",
        ) from error
    except ai_summary.AISummaryNotConfigured as error:
        document_crud.update_document_summary(
            db,
            db_document,
            ai_summary="",
            ai_model=None,
            ai_error=str(error),
            ai_summary_meta={},
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except ai_summary.AISummaryError as error:
        document_crud.update_document_summary(
            db,
            db_document,
            ai_summary="",
            ai_model=None,
            ai_error=str(error),
            ai_summary_meta={},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI summary generation failed",
        ) from error
    except Exception as error:
        document_crud.update_document_summary(
            db,
            db_document,
            ai_summary="",
            ai_model=None,
            ai_error=str(error),
            ai_summary_meta={},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI summary generation failed",
        ) from error

    return document_crud.update_document_summary(
        db,
        db_document,
        ai_summary=summary,
        ai_model=model_name,
        ai_error=None,
        ai_summary_meta={
            "provider": settings.ai_provider,
            "privacy": privacy.meta.as_dict(),
            "generated_at": utc_now().isoformat(),
        },
    )


@router.post("/{document_id}/content-review", response_model=DocumentRead)
async def review_document_content(
    document_id: int,
    payload: DocumentReviewRequest,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    rate_limit = 5 if payload.mode == "quick" else 1
    await enforce_rate_limit(
        f"user:{current_session.user_id}",
        f"content-review-{payload.mode}",
        limit=rate_limit,
    )
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    if db_document.status != "processed" or not db_document.extracted_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document must be analyzed first",
        )

    require_external_text_consent(payload.consent_to_external_processing)
    chunks = document_crud.get_document_chunks(db, db_document.id)
    review_chunks = chunks or [
        ai_content_review.ReviewChunkData(
            chunk_index=0,
            page_number=None,
            text=db_document.extracted_text,
            extraction_quality=db_document.extraction_quality,
        )
    ]
    privacy = PIIMaskingSession()
    try:
        masked_review_chunks = [
            ai_content_review.ReviewChunkData(
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                text=privacy.mask(chunk.text),
                extraction_method=getattr(chunk, "extraction_method", "unknown"),
                extraction_quality=getattr(
                    chunk, "extraction_quality", "unknown"
                ),
                confidence=getattr(chunk, "confidence", None),
                uncertain_region_count=getattr(
                    chunk, "uncertain_region_count", 0
                ),
            )
            for chunk in review_chunks
        ]
        result = await run_in_threadpool(
            ai_content_review.review_document_content,
            masked_review_chunks,
            payload.mode,
        )
        review_text = privacy.restore(result.text)
    except PIIMaskingUnavailable as error:
        _store_content_review_error(db, db_document, payload.mode, error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except PIIMaskingError as error:
        _store_content_review_error(db, db_document, payload.mode, error)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI content review privacy processing failed",
        ) from error
    except ai_content_review.ContentReviewNotConfigured as error:
        _store_content_review_error(db, db_document, payload.mode, error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except ai_content_review.ContentReviewTooLarge as error:
        _store_content_review_error(db, db_document, payload.mode, error)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(error),
        ) from error
    except ai_content_review.ContentReviewError as error:
        _store_content_review_error(db, db_document, payload.mode, error)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI content review failed",
        ) from error
    except Exception as error:
        _store_content_review_error(db, db_document, payload.mode, error)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI content review failed",
        ) from error

    return document_crud.update_document_content_review(
        db,
        db_document,
        content_review=review_text,
        content_review_model=result.model,
        content_review_error=None,
        content_review_mode=result.mode,
        content_review_meta={
            "mode": result.mode,
            "complete": result.complete,
            "batch_count": result.batch_count,
            "total_chars": db_document.char_count,
            "reviewed_chars": (
                db_document.char_count
                if result.complete
                else min(result.reviewed_chars, db_document.char_count)
            ),
            "provider": settings.ai_provider,
            "extraction_quality": db_document.extraction_quality,
            "requires_manual_review": db_document.extraction_quality_meta.get(
                "requires_manual_review", False
            ),
            "reviewed_at": utc_now().isoformat(),
            "privacy": privacy.meta.as_dict(),
        },
    )


@router.post("/{document_id}/layout-review", response_model=DocumentRead)
async def review_document_layout(
    document_id: int,
    payload: DocumentLayoutReviewRequest | None = None,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Document:
    provider = settings.ai_provider.strip().lower()
    external_processing = provider != "ollama"
    external_consent = bool(
        payload is not None and payload.consent_to_external_image_processing
    )
    if external_processing and not external_consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit consent to external image processing is required",
        )
    await enforce_rate_limit(f"user:{current_session.user_id}", "layout-review", limit=5)
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    if db_document.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Layout review is available only for PDF documents",
        )
    if (
        provider == "gemini"
        and settings.gemini_service_tier == "unpaid"
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Original PDF page images are blocked for unpaid Gemini. "
                "Create a verified protected copy and run protected layout review."
            ),
        )

    try:
        result = await run_in_threadpool(
            ai_layout_review.review_pdf_layout,
            resolve_stored_path(db_document.stored_path),
        )
    except ai_layout_review.LayoutReviewNotConfigured as error:
        _store_layout_review_error(db, db_document, error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except ai_layout_review.LayoutReviewInputError as error:
        _store_layout_review_error(db, db_document, error)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except ai_layout_review.LayoutReviewError as error:
        _store_layout_review_error(db, db_document, error)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI layout review failed",
        ) from error
    except Exception as error:
        _store_layout_review_error(db, db_document, error)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI layout review failed",
        ) from error

    return document_crud.update_document_layout_review(
        db,
        db_document,
        layout_review=result.text,
        layout_review_model=result.model,
        layout_review_error=None,
        layout_review_meta={
            "complete": result.complete,
            "total_pages": result.total_pages,
            "reviewed_pages": result.reviewed_pages,
            "dpi": result.dpi,
            "requested_dpi": settings.layout_review_dpi,
            "adaptive_dpi": result.dpi < settings.layout_review_dpi,
            "provider": settings.ai_provider,
            "external_processing": external_processing,
            "external_image_processing_consent": (
                external_processing and external_consent
            ),
            "standard": ai_layout_review.RK_LAYOUT_STANDARD_REFERENCE,
            "standard_source": ai_layout_review.RK_LAYOUT_STANDARD_SOURCE,
            "reviewed_at": utc_now().isoformat(),
        },
    )


def _store_content_review_error(
    db: Session,
    db_document: Document,
    mode: str,
    error: Exception,
) -> None:
    document_crud.update_document_content_review(
        db,
        db_document,
        content_review="",
        content_review_model=None,
        content_review_error=str(error),
        content_review_mode=mode,
        content_review_meta={},
    )


def _store_layout_review_error(
    db: Session,
    db_document: Document,
    error: Exception,
) -> None:
    document_crud.update_document_layout_review(
        db,
        db_document,
        layout_review="",
        layout_review_model=None,
        layout_review_error=str(error),
        layout_review_meta={},
    )


@router.post("/{document_id}/ask", response_model=AIChatResponse)
async def ask_document_question(
    document_id: int,
    payload: AIChatRequest,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> AIChatResponse:
    await enforce_rate_limit(f"user:{current_session.user_id}", "ask", limit=10)
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    if db_document.status != "processed" or not db_document.extracted_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document must be analyzed first",
        )

    from types import SimpleNamespace
    from app.services.ai.grounded import analyze_chunks
    from app.services.documents.retrieval import retrieve
    from app.services.documents.chunks import split_text_into_chunks

    chunks = list(document_crud.get_document_chunks(db, db_document.id))
    if not chunks:
        chunks = [SimpleNamespace(
            chunk_index=i, page_number=None, text=text,
            extraction_method="unknown", extraction_quality=db_document.extraction_quality,
            uncertain_region_count=0,
        ) for i, text in enumerate(split_text_into_chunks(db_document.extracted_text))]
    history = [message.model_dump() for message in payload.history]
    try:
        selected = chunks
        retrieval_method, limitations = "full_document", []
        if payload.mode == "question":
            # Include recent user wording for follow-up questions without treating answers as evidence.
            query = " ".join(message["content"] for message in history[-4:] if message["role"] == "user")
            retrieval = await run_in_threadpool(retrieve, chunks, query + " " + payload.question)
            selected, retrieval_method, limitations = retrieval.chunks, retrieval.method, retrieval.limitations
        return await run_in_threadpool(
            analyze_chunks, selected, payload.question, mode=payload.mode,
            history=history, retrieval_method=retrieval_method,
            limitations=limitations, total_chunks=len(chunks),
        )
    except AIProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> FileResponse:
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    return FileResponse(
        resolve_stored_path(db_document.stored_path),
        media_type=db_document.content_type,
        filename=db_document.filename,
        headers={"Cache-Control": "private, no-store"},
    )


def _processed_pdf_path(db_document: Document):
    path = resolve_stored_path(db_document.stored_path)
    if db_document.content_type != "application/pdf" or not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file is not available")
    return path


@router.get("/{document_id}/pages", response_model=DocumentPages)
def read_document_pages(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> DocumentPages:
    """Page count of the original PDF and the extracted text of each page (from chunks)."""
    from app.services.documents.viewer import ViewerError, page_count

    db_document = get_document_or_404(db, document_id, current_session.user_id)
    try:
        count = page_count(_processed_pdf_path(db_document))
    except ViewerError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    texts: dict[int, list[str]] = {}
    for chunk in document_crud.get_document_chunks(db, db_document.id):
        if chunk.page_number:
            texts.setdefault(chunk.page_number, []).append(chunk.text)
    return DocumentPages(
        document_id=db_document.id,
        page_count=count,
        pages=[
            DocumentPageText(page=page, text=re.sub(r"\n\s*\n+", "\n", "\n".join(parts)).strip())
            for page, parts in sorted(texts.items())
        ],
    )


@router.get("/{document_id}/pages/{page_number}")
def render_document_page(
    document_id: int,
    page_number: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Response:
    from app.services.documents.tools import DocumentToolError, render_pdf_page

    db_document = get_document_or_404(db, document_id, current_session.user_id)
    try:
        data = render_pdf_page(_processed_pdf_path(db_document), page_number, dpi=110)
    except DocumentToolError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.post("/{document_id}/locate", response_model=LocateQuoteResponse)
def locate_document_quote(
    document_id: int,
    payload: LocateQuoteRequest,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> LocateQuoteResponse:
    """Where a quote is on the original PDF, as rectangles relative to the page size (0..1)."""
    from app.services.documents.viewer import ViewerError, locate_quote

    db_document = get_document_or_404(db, document_id, current_session.user_id)
    try:
        location = locate_quote(_processed_pdf_path(db_document), payload.quote, payload.page)
    except ViewerError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    return LocateQuoteResponse(page=location.page, matched=location.matched, rects=location.rects)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> None:
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    stored_path = db_document.stored_path
    try:
        document_crud.delete_document(db, db_document)
    except AIAnalysisJobsActive as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (AIProviderNotConfigured, AIAnalysisJobError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="External AI copy cleanup is temporarily unavailable",
        ) from error
    except AIProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="External AI copy could not be deleted",
        ) from error
    remove_stored_file(stored_path)
    return None


@router.get("/{document_id}/review", response_model=ContractReview)
def review_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> ContractReview:
    """Rule-based pre-signing checks; no AI model and no data leave the server."""
    db_document = get_document_or_404(db, document_id, current_session.user_id)
    if db_document.status != "processed" or not db_document.extracted_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document must be analyzed first",
        )
    from types import SimpleNamespace
    from app.services.documents.chunks import split_text_into_chunks
    from app.services.documents.contract_review import REVIEW_CHECKS, review_chunks

    chunks = list(document_crud.get_document_chunks(db, db_document.id)) or [
        SimpleNamespace(chunk_index=i, page_number=None, text=text)
        for i, text in enumerate(split_text_into_chunks(db_document.extracted_text))
    ]
    result = review_chunks(chunks)
    return ContractReview(
        document_id=db_document.id, kind=result["kind"],
        findings=[ReviewFinding(code=f.code, severity=f.severity, quote=f.quote, page=f.page, params=f.params)
                  for f in result["findings"]],
        checks=REVIEW_CHECKS + (["sections"] if result["kind"] == "contract" else []),
    )
