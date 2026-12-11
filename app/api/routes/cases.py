from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_session
from app.api.routes.library import ask_library
from app.core.database import get_db
from app.crud import document as document_crud
from app.models.case import Case, CaseDocument, CaseFact
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.session import UserSession
from app.schemas.case import (
    DATE_KEYS, CaseCreate, CaseDeadline, CaseDetail, CaseDocumentAdd, CaseDocumentRead, CaseFactWrite,
    CaseRename, CaseReview, CaseSummary,
)
from app.schemas.library import LibraryAskRequest, LibraryAskResponse
from app.services.case_extraction_jobs import request_extraction
from app.services.documents.case_analysis import (
    build_contradictions, build_deadlines, build_parties, build_timeline, fact_read,
)
from app.services.documents.case_calendar import render_deadlines_ics
from app.services.documents.case_report import (
    render_case_report_docx, render_case_report_html, render_case_report_markdown,
)
from app.services.documents.case_review import review_case_documents
from app.services.rate_limit import enforce_rate_limit

router = APIRouter()
MAX_CASES_PER_USER = 100
MAX_DOCUMENTS_PER_CASE = 30


def get_case_or_404(db: Session, case_id: int, user_id: int) -> Case:
    case = db.scalar(select(Case).where(Case.id == case_id, Case.user_id == user_id))
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Case {case_id} was not found")
    return case


def _case_document_ids(db: Session, case_id: int) -> list[int]:
    return list(db.scalars(
        select(CaseDocument.document_id).where(CaseDocument.case_id == case_id).order_by(CaseDocument.id)
    ).all())


def _load_case_chunks(db: Session, case_id: int) -> tuple[list[int], list, dict[int, str], dict[int, list]]:
    ids = _case_document_ids(db, case_id)
    rows = db.execute(select(Document.id, Document.filename, Document.status).where(Document.id.in_(ids))).all() if ids else []
    filenames = {row.id: row.filename for row in rows}
    chunks_by_document: dict[int, list] = {doc_id: [] for doc_id in ids}
    if ids:
        for chunk in db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id.in_(ids))
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        ).all():
            chunks_by_document[chunk.document_id].append(chunk)
    return ids, rows, filenames, chunks_by_document


def build_detail(db: Session, case: Case) -> CaseDetail:
    ids, rows, filenames, chunks_by_document = _load_case_chunks(db, case.id)
    facts = list(db.scalars(
        select(CaseFact).where(CaseFact.case_id == case.id).order_by(CaseFact.document_id, CaseFact.id)
    ).all())
    extracted = {fact.document_id for fact in facts}
    order = {doc_id: index for index, doc_id in enumerate(ids)}
    links = {link.document_id: link for link in db.scalars(
        select(CaseDocument).where(CaseDocument.case_id == case.id)
    ).all()}
    return CaseDetail(
        id=case.id, name=case.name, created_at=case.created_at,
        documents=[
            CaseDocumentRead(
                document_id=row.id, filename=row.filename, status=row.status,
                facts_extracted=row.id in extracted,
                extract_status=links[row.id].extract_status,
                extract_progress=links[row.id].extract_progress,
                extract_error=links[row.id].extract_error,
            )
            for row in sorted(rows, key=lambda r: order[r.id])
        ],
        parties=build_parties(chunks_by_document, filenames),
        facts=[fact_read(fact, filenames) for fact in facts],
        timeline=build_timeline(facts, filenames),
        contradictions=build_contradictions(facts, filenames),
    )


@router.get("", response_model=list[CaseSummary])
def list_cases(
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> list[CaseSummary]:
    counts = dict(db.execute(
        select(CaseDocument.case_id, func.count()).group_by(CaseDocument.case_id)
    ).all())
    cases = db.scalars(
        select(Case).where(Case.user_id == current_session.user_id).order_by(Case.created_at.desc(), Case.id.desc())
    ).all()
    return [CaseSummary(id=c.id, name=c.name, documents_count=counts.get(c.id, 0), created_at=c.created_at) for c in cases]


@router.post("", response_model=CaseDetail, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreate,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    owned = db.scalar(select(func.count()).select_from(Case).where(Case.user_id == current_session.user_id))
    if owned >= MAX_CASES_PER_USER:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Case limit reached")
    case = Case(user_id=current_session.user_id, name=payload.name)
    db.add(case)
    db.commit()
    db.refresh(case)
    return build_detail(db, case)


def get_today_date() -> date:
    return date.today()


def _deadline_rows(db: Session, user_id: int):
    return db.execute(
        select(CaseFact, Case.name, Document.filename)
        .join(Case, Case.id == CaseFact.case_id)
        .join(Document, Document.id == CaseFact.document_id)
        .where(
            Case.user_id == user_id,
            CaseFact.key.in_(["due_date", "delivery_date"]),
            CaseFact.text_matched.is_(True),
            CaseFact.value_checked.is_(True),
        )
    ).all()


@router.get("/deadlines", response_model=list[CaseDeadline])
def list_deadlines(
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
    today: date = Depends(get_today_date),
) -> list[CaseDeadline]:
    return build_deadlines(_deadline_rows(db, current_session.user_id), today)


@router.get("/deadlines.ics")
def export_deadlines_ics(
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
    today: date = Depends(get_today_date),
) -> Response:
    """All confirmed deadlines as an iCalendar file for Outlook / Google Calendar / phone."""
    deadlines = build_deadlines(_deadline_rows(db, current_session.user_id), today)
    return Response(
        content=render_deadlines_ics(deadlines),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="novad-deadlines.ics"'},
    )


@router.get("/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    return build_detail(db, get_case_or_404(db, case_id, current_session.user_id))


@router.patch("/{case_id}", response_model=CaseDetail)
def rename_case(
    case_id: int,
    payload: CaseRename,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    case = get_case_or_404(db, case_id, current_session.user_id)
    case.name = payload.name
    db.commit()
    return build_detail(db, case)


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(
    case_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> None:
    case = get_case_or_404(db, case_id, current_session.user_id)
    db.execute(delete(CaseFact).where(CaseFact.case_id == case.id))
    db.execute(delete(CaseDocument).where(CaseDocument.case_id == case.id))
    from app.models.ai_feedback import AIFeedback

    db.execute(delete(AIFeedback).where(AIFeedback.case_id == case.id))
    db.delete(case)
    db.commit()


@router.post("/{case_id}/documents", response_model=CaseDetail)
def add_case_document(
    case_id: int,
    payload: CaseDocumentAdd,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    case = get_case_or_404(db, case_id, current_session.user_id)
    # Ownership is checked here: a case may only ever contain the user's own documents.
    if document_crud.get_document(db, payload.document_id, current_session.user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Document {payload.document_id} was not found")
    ids = _case_document_ids(db, case.id)
    if payload.document_id not in ids:
        if len(ids) >= MAX_DOCUMENTS_PER_CASE:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="Case document limit reached")
        db.add(CaseDocument(case_id=case.id, document_id=payload.document_id))
        db.commit()
    return build_detail(db, case)


@router.delete("/{case_id}/documents/{document_id}", response_model=CaseDetail)
def remove_case_document(
    case_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    case = get_case_or_404(db, case_id, current_session.user_id)
    db.execute(delete(CaseFact).where(CaseFact.case_id == case.id, CaseFact.document_id == document_id))
    db.execute(delete(CaseDocument).where(CaseDocument.case_id == case.id, CaseDocument.document_id == document_id))
    db.commit()
    return build_detail(db, case)


@router.post(
    "/{case_id}/documents/{document_id}/extract",
    response_model=CaseDetail,
    status_code=status.HTTP_202_ACCEPTED,
)
async def extract_case_document(
    case_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    """Queue term extraction for one document; the worker runs it and the UI polls the case."""
    await enforce_rate_limit(f"user:{current_session.user_id}", "case_extract", limit=10)
    case = get_case_or_404(db, case_id, current_session.user_id)
    link = db.scalar(select(CaseDocument).where(
        CaseDocument.case_id == case.id, CaseDocument.document_id == document_id,
    ))
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Document is not part of this case")
    document = document_crud.get_document(db, document_id, current_session.user_id)
    chunks = document_crud.get_document_chunks(db, document_id) if document else []
    if document is None or document.status != "processed" or not chunks:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Document must be analyzed first")
    if link.extract_status not in {"pending", "running"}:
        request_extraction(db, link)
    return build_detail(db, case)


def _checked_fact_value(key: str, value: str) -> str:
    if key in DATE_KEYS:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Date must be YYYY-MM-DD") from error
    try:
        number = Decimal(value.replace(" ", "").replace(",", "."))
    except InvalidOperation as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Value must be a number") from error
    return f"{number.normalize():f}"


def _apply_manual_fact(fact: CaseFact, payload: CaseFactWrite) -> None:
    fact.key = payload.key
    fact.value = _checked_fact_value(payload.key, payload.value)
    fact.unit = payload.unit.strip()
    fact.page = payload.page
    fact.quote = payload.note.strip() or "Введено вручную"
    # the lawyer vouches for the value: it counts as confirmed (timeline, deadlines, contradictions)
    fact.text_matched = True
    fact.value_checked = True
    fact.manual = True


@router.post("/{case_id}/facts", response_model=CaseDetail, status_code=status.HTTP_201_CREATED)
def add_case_fact(
    case_id: int,
    payload: CaseFactWrite,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    case = get_case_or_404(db, case_id, current_session.user_id)
    if payload.document_id not in _case_document_ids(db, case.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Document is not part of this case")
    fact = CaseFact(case_id=case.id, document_id=payload.document_id, chunk_index=0)
    _apply_manual_fact(fact, payload)
    db.add(fact)
    db.commit()
    return build_detail(db, case)


def _fact_or_404(db: Session, case: Case, fact_id: int) -> CaseFact:
    fact = db.scalar(select(CaseFact).where(CaseFact.id == fact_id, CaseFact.case_id == case.id))
    if fact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Fact {fact_id} was not found")
    return fact


@router.put("/{case_id}/facts/{fact_id}", response_model=CaseDetail)
def correct_case_fact(
    case_id: int,
    fact_id: int,
    payload: CaseFactWrite,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    case = get_case_or_404(db, case_id, current_session.user_id)
    fact = _fact_or_404(db, case, fact_id)
    if payload.document_id != fact.document_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A fact cannot move to another document")
    _apply_manual_fact(fact, payload)
    db.commit()
    return build_detail(db, case)


@router.delete("/{case_id}/facts/{fact_id}", response_model=CaseDetail)
def delete_case_fact(
    case_id: int,
    fact_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    case = get_case_or_404(db, case_id, current_session.user_id)
    db.delete(_fact_or_404(db, case, fact_id))
    db.commit()
    return build_detail(db, case)


@router.get("/{case_id}/review", response_model=CaseReview)
def review_case(
    case_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseReview:
    case = get_case_or_404(db, case_id, current_session.user_id)
    _, _, filenames, chunks_by_document = _load_case_chunks(db, case.id)
    return CaseReview(case_id=case.id, findings=review_case_documents(chunks_by_document, filenames))


@router.get("/{case_id}/report")
def export_case_report(
    case_id: int,
    format: Literal["md", "html", "docx"] = Query("md"),
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Response:
    case = get_case_or_404(db, case_id, current_session.user_id)
    detail = build_detail(db, case)
    _, _, filenames, chunks_by_document = _load_case_chunks(db, case.id)
    review = CaseReview(case_id=case.id, findings=review_case_documents(chunks_by_document, filenames))
    if format == "docx":
        content = render_case_report_docx(detail, review)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif format == "html":
        content = render_case_report_html(detail, review)
        media_type = "text/html; charset=utf-8"
    else:
        content = render_case_report_markdown(detail, review)
        media_type = "text/markdown; charset=utf-8"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="case-{case.id}-report.{format}"'},
    )


@router.post("/{case_id}/ask", response_model=LibraryAskResponse)
async def ask_case(
    case_id: int,
    payload: LibraryAskRequest,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> LibraryAskResponse:
    case = get_case_or_404(db, case_id, current_session.user_id)
    ids = _case_document_ids(db, case.id)
    if not ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="The case has no documents")
    return await ask_library(
        payload.model_copy(update={"document_ids": ids}), db, current_session
    )
