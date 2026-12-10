from dataclasses import replace
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_session, get_document_or_404
from app.core.database import get_db
from app.models.session import UserSession
from app.schemas.library import (
    LibraryAskRequest,
    LibraryAskResponse,
    LibrarySource,
    PseudonymizedDocument,
    RestoreRequest,
    RestoredText,
)
from app.services.ai.grounded import analyze_chunks
from app.services.ai.provider import AIProviderError
from app.services.documents.library import LIBRARY_MAX_PER_DOCUMENT, LIBRARY_TOP_K, load_library_chunks
from app.services.documents.retrieval import retrieve
from app.services.pii_masking import (
    PIIMaskingError,
    PIIMaskingSession,
    PIIMaskingUnavailable,
)
from app.services.rate_limit import enforce_rate_limit

router = APIRouter()


def _restore_response(result: LibraryAskResponse, privacy: PIIMaskingSession) -> None:
    """Put original values back into everything the user will read."""
    result.answer = privacy.restore(result.answer)
    result.limitations = [privacy.restore(item) for item in result.limitations]
    for conclusion in result.conclusions:
        conclusion.observation = privacy.restore(conclusion.observation)
        conclusion.suggestion = privacy.restore(conclusion.suggestion)
        for citation in conclusion.citations:
            citation.quote = privacy.restore(citation.quote)


def _mask_inputs(privacy: PIIMaskingSession, chunks, question: str, history: list[dict]):
    masked = [replace(chunk, text=privacy.mask(chunk.text)) for chunk in chunks]
    return (
        masked,
        privacy.mask(question),
        [{**message, "content": privacy.mask(message["content"])} for message in history],
    )


@router.post("/ask", response_model=LibraryAskResponse)
async def ask_library(
    payload: LibraryAskRequest,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> LibraryAskResponse:
    await enforce_rate_limit(f"user:{current_session.user_id}", "library_ask", limit=10)
    scope = load_library_chunks(db, current_session.user_id, document_ids=payload.document_ids)
    if not scope.chunks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No processed documents are available to search",
        )

    history = [message.model_dump() for message in payload.history]
    query = " ".join(m["content"] for m in history[-4:] if m["role"] == "user")
    privacy = PIIMaskingSession() if payload.pseudonymize else None
    try:
        # Rank on the original text locally; mask only the few chunks sent to the model.
        retrieval = await run_in_threadpool(
            retrieve,
            scope.chunks,
            query + " " + payload.question,
            top_k=LIBRARY_TOP_K,
            max_per_document=LIBRARY_MAX_PER_DOCUMENT,
        )
        selected = retrieval.chunks
        question = payload.question
        if privacy is not None:
            selected, question, history = await run_in_threadpool(
                _mask_inputs, privacy, selected, question, history
            )
        by_index = {chunk.chunk_index: chunk for chunk in selected}
        source_names = {
            index: f"{scope.filenames[chunk.document_id]}" for index, chunk in by_index.items()
        }
        analysis = await run_in_threadpool(
            analyze_chunks, selected, question, mode="question", history=history,
            retrieval_method=retrieval.method,
            limitations=[*scope.limitations, *retrieval.limitations],
            total_chunks=len(scope.chunks), source_names=source_names,
        )
        result = LibraryAskResponse(**analysis.model_dump())
        for conclusion in result.conclusions:
            for citation in conclusion.citations:
                source = by_index.get(citation.chunk_index)
                if source is not None:
                    citation.document_id = source.document_id
                    citation.document_name = scope.filenames[source.document_id]
        if privacy is not None:
            _restore_response(result, privacy)
            result.privacy_applied = True
            result.masked_entity_count = privacy.meta.entity_count
    except AIProviderError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    except PIIMaskingUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    except PIIMaskingError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(error)) from error

    used = Counter(chunk.document_id for chunk in selected)
    result.sources = [
        LibrarySource(document_id=doc_id, filename=scope.filenames[doc_id], chunks_used=count)
        for doc_id, count in used.items()
    ]
    result.documents_searched = len(scope.filenames)
    result.documents_total = scope.documents_total
    return result


@router.post("/pseudonymize/{document_id}", response_model=PseudonymizedDocument)
async def pseudonymize_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> PseudonymizedDocument:
    """Return the text with stable placeholders plus the key to reverse them.

    Nothing is stored: the mapping exists only in this response, for the document owner.
    """
    await enforce_rate_limit(f"user:{current_session.user_id}", "pseudonymize", limit=5)
    document = get_document_or_404(db, document_id, current_session.user_id)
    if document.status != "processed" or not document.extracted_text.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Document must be analyzed first")
    privacy = PIIMaskingSession()
    try:
        text = await run_in_threadpool(privacy.mask, document.extracted_text)
    except PIIMaskingUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    meta = privacy.meta
    return PseudonymizedDocument(
        document_id=document.id, filename=document.filename, text=text,
        mapping=privacy.mapping(), entity_count=meta.entity_count, categories=meta.categories,
    )


@router.post("/restore", response_model=RestoredText)
def restore_text(
    payload: RestoreRequest,
    current_session: UserSession = Depends(get_current_session),
) -> RestoredText:
    try:
        privacy = PIIMaskingSession.from_mapping(payload.mapping)
        restored = privacy.restore(payload.text)
    except PIIMaskingError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
    count = sum(payload.text.count(token) for token in payload.mapping)
    return RestoredText(text=restored, restored_count=count)
