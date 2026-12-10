from datetime import date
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
    CaseCreate, CaseDeadline, CaseDetail, CaseDocumentAdd, CaseDocumentRead, CaseReview, CaseSummary,
)
from app.schemas.library import LibraryAskRequest, LibraryAskResponse
from app.services.ai.case_facts import extract_document_facts
from app.services.ai.provider import AIProviderError
from app.services.documents.case_analysis import (
    build_contradictions, build_deadlines, build_parties, build_timeline, fact_read,
)
from app.services.documents.case_report import (
    render_case_report_html, render_case_report_markdown,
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
    return CaseDetail(
        id=case.id, name=case.name, created_at=case.created_at,
        documents=[
            CaseDocumentRead(document_id=row.id, filename=row.filename, status=row.status,
                             facts_extracted=row.id in extracted)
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


@router.get("/deadlines", response_model=list[CaseDeadline])
def list_deadlines(
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
    today: date = Depends(get_today_date),
) -> list[CaseDeadline]:
    rows = db.execute(
        select(CaseFact, Case.name, Document.filename)
        .join(Case, Case.id == CaseFact.case_id)
        .join(Document, Document.id == CaseFact.document_id)
        .where(
            Case.user_id == current_session.user_id,
            CaseFact.key.in_(["due_date", "delivery_date"]),
            CaseFact.text_matched.is_(True),
            CaseFact.value_checked.is_(True),
        )
    ).all()
    return build_deadlines(rows, today)


@router.get("/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    return build_detail(db, get_case_or_404(db, case_id, current_session.user_id))


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(
    case_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> None:
    case = get_case_or_404(db, case_id, current_session.user_id)
    db.execute(delete(CaseFact).where(CaseFact.case_id == case.id))
    db.execute(delete(CaseDocument).where(CaseDocument.case_id == case.id))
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


@router.post("/{case_id}/documents/{document_id}/extract", response_model=CaseDetail)
async def extract_case_document(
    case_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> CaseDetail:
    """Read dates, amounts and deadlines from one document; one call per document keeps requests short."""
    await enforce_rate_limit(f"user:{current_session.user_id}", "case_extract", limit=10)
    case = get_case_or_404(db, case_id, current_session.user_id)
    if document_id not in _case_document_ids(db, case.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Document is not part of this case")
    document = document_crud.get_document(db, document_id, current_session.user_id)
    chunks = document_crud.get_document_chunks(db, document_id) if document else []
    if document is None or document.status != "processed" or not chunks:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Document must be analyzed first")
    try:
        facts = await run_in_threadpool(extract_document_facts, chunks)
    except AIProviderError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    db.execute(delete(CaseFact).where(CaseFact.case_id == case.id, CaseFact.document_id == document_id))
    for fact in facts:
        db.add(CaseFact(
            case_id=case.id, document_id=document_id, key=fact.key, value=fact.value[:200],
            unit=fact.unit, quote=fact.quote, page=fact.page, chunk_index=fact.chunk_index,
            text_matched=fact.text_matched, value_checked=fact.value_checked,
        ))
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
    format: Literal["md", "html"] = Query("md"),
    db: Session = Depends(get_db),
    current_session: UserSession = Depends(get_current_session),
) -> Response:
    case = get_case_or_404(db, case_id, current_session.user_id)
    detail = build_detail(db, case)
    _, _, filenames, chunks_by_document = _load_case_chunks(db, case.id)
    review = CaseReview(case_id=case.id, findings=review_case_documents(chunks_by_document, filenames))
    if format == "html":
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
