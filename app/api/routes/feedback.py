"""Feedback on AI answers: "this answer is wrong" (with an optional comment) or "helpful"."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_session
from app.core.database import get_db
from app.models.ai_feedback import AIFeedback
from app.models.case import Case
from app.models.document import Document
from app.models.session import UserSession
from app.schemas.feedback import FeedbackCreate, FeedbackRead, FeedbackVerdict
from app.services.rate_limit import enforce_rate_limit

router = APIRouter()


def _owned_document_ids(db: Session, user_id: int, ids: list[int]) -> set[int]:
    if not ids:
        return set()
    return set(db.scalars(select(Document.id).where(Document.user_id == user_id, Document.id.in_(ids))).all())


@router.post("", response_model=FeedbackRead, status_code=status.HTTP_201_CREATED)
async def create_feedback(
    payload: FeedbackCreate,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> AIFeedback:
    user_id = current_session.user_id
    await enforce_rate_limit(f"user:{user_id}", "feedback", limit=60)
    if payload.scope == "document_chat" and payload.document_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="document_id is required for document chat")
    if payload.scope == "case" and payload.case_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="case_id is required for a case answer")
    if payload.document_id is not None and not _owned_document_ids(db, user_id, [payload.document_id]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Document {payload.document_id} was not found")
    if payload.case_id is not None and db.scalar(
        select(Case.id).where(Case.id == payload.case_id, Case.user_id == user_id)
    ) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Case {payload.case_id} was not found")
    # Keep only the user's own documents; foreign ids are dropped silently, never revealed.
    owned_sources = _owned_document_ids(db, user_id, payload.source_document_ids)
    sources = [doc_id for doc_id in dict.fromkeys(payload.source_document_ids) if doc_id in owned_sources]
    feedback = AIFeedback(
        user_id=user_id,
        scope=payload.scope,
        verdict=payload.verdict,
        document_id=payload.document_id,
        case_id=payload.case_id,
        source_document_ids=sources,
        question=payload.question.strip(),
        answer=payload.answer.strip(),
        comment=payload.comment.strip(),
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)
    return feedback


@router.get("", response_model=list[FeedbackRead])
def list_feedback(
    verdict: FeedbackVerdict | None = Query(default=None),
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> list[AIFeedback]:
    query = select(AIFeedback).where(AIFeedback.user_id == current_session.user_id)
    if verdict is not None:
        query = query.where(AIFeedback.verdict == verdict)
    return list(db.scalars(query.order_by(AIFeedback.id.desc()).limit(500)).all())


@router.delete("/{feedback_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_feedback(
    feedback_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> None:
    feedback = db.scalar(
        select(AIFeedback).where(AIFeedback.id == feedback_id, AIFeedback.user_id == current_session.user_id)
    )
    if feedback is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Feedback {feedback_id} was not found")
    db.delete(feedback)
    db.commit()
