"""Case term extraction as a worker job.

A 100-page document is ~15 model calls of ~15 s each: far too long for one HTTP request.
The endpoint only marks the case document `pending`; the worker claims it, reports progress
per batch and stores the facts. Facts the lawyer entered by hand (`manual`) are never replaced.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
import logging
from types import SimpleNamespace

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.database import create_session
from app.crud import document as document_crud
from app.models._utils import utc_now
from app.models.case import CaseDocument, CaseFact
from app.services.ai.case_facts import extract_document_facts
from app.services.ai.provider import AIProviderError

logger = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]
STALE_RUNNING_AFTER = timedelta(minutes=30)  # a worker that died mid-job


def request_extraction(db: Session, link: CaseDocument) -> None:
    link.extract_status = "pending"
    link.extract_progress = 0
    link.extract_error = None
    link.extract_requested_at = utc_now()
    db.commit()


def claim_next_case_extraction(db: Session) -> CaseDocument | None:
    stale = utc_now() - STALE_RUNNING_AFTER
    link = db.scalar(
        select(CaseDocument)
        .where(or_(
            CaseDocument.extract_status == "pending",
            (CaseDocument.extract_status == "running") & (CaseDocument.extract_requested_at < stale),
        ))
        .order_by(CaseDocument.extract_requested_at, CaseDocument.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if link is None:
        return None
    link.extract_status = "running"
    link.extract_requested_at = utc_now()  # restarts the stale timer
    db.commit()
    db.refresh(link)
    return link


def _set(session_factory: SessionFactory, link_id: int, **values) -> None:
    with session_factory() as db:
        link = db.get(CaseDocument, link_id)
        if link is None:
            return
        for name, value in values.items():
            setattr(link, name, value)
        db.commit()


def process_case_extraction(link_id: int, session_factory: SessionFactory = create_session) -> None:
    with session_factory() as db:
        link = db.get(CaseDocument, link_id)
        if link is None:
            return
        case_id, document_id = link.case_id, link.document_id
        chunks = document_crud.get_document_chunks(db, document_id)
        chunks = [(c.chunk_index, c.page_number, c.text) for c in chunks]
    if not chunks:
        _set(session_factory, link_id, extract_status="failed", extract_error="Document must be analyzed first")
        return

    chunk_objects = [SimpleNamespace(chunk_index=i, page_number=p, text=t) for i, p, t in chunks]

    def progress(done: int, total: int) -> None:
        _set(session_factory, link_id, extract_progress=int(done * 100 / max(total, 1)))

    try:
        facts = extract_document_facts(chunk_objects, progress=progress)
    except AIProviderError as error:
        _set(session_factory, link_id, extract_status="failed", extract_error=str(error)[:500])
        return
    except Exception:
        logger.exception("Case extraction %s failed", link_id)
        _set(session_factory, link_id, extract_status="failed", extract_error="Internal error during extraction")
        return

    with session_factory() as db:
        link = db.get(CaseDocument, link_id)
        if link is None:  # removed from the case while the model was running
            return
        db.execute(delete(CaseFact).where(
            CaseFact.case_id == case_id, CaseFact.document_id == document_id, CaseFact.manual.is_(False),
        ))
        for fact in facts:
            db.add(CaseFact(
                case_id=case_id, document_id=document_id, key=fact.key, value=fact.value[:200],
                unit=fact.unit, quote=fact.quote, page=fact.page, chunk_index=fact.chunk_index,
                text_matched=fact.text_matched, value_checked=fact.value_checked,
            ))
        link.extract_status = "done"
        link.extract_progress = 100
        link.extract_error = None
        db.commit()


def run_next_case_extraction(session_factory: SessionFactory = create_session) -> bool:
    with session_factory() as db:
        link = claim_next_case_extraction(db)
        if link is None:
            return False
        link_id = link.id
    process_case_extraction(link_id, session_factory=session_factory)
    return True
