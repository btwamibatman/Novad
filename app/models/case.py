from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models._utils import utc_now


class Case(Base):
    """A group of related documents (contract, appendices, invoices) reviewed together."""

    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CaseDocument(Base):
    __tablename__ = "case_documents"
    __table_args__ = (UniqueConstraint("case_id", "document_id", name="uq_case_documents_pair"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    # term extraction runs in the worker: none | pending | running | done | failed
    extract_status: Mapped[str] = mapped_column(
        String(20), index=True, default="none", server_default="none", nullable=False
    )
    extract_progress: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    extract_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extract_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CaseFact(Base):
    """One verifiable term (date, amount, deadline) extracted from a document of a case."""

    __tablename__ = "case_facts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    key: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    text_matched: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    value_checked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # entered or corrected by the lawyer; kept when the model re-extracts the document
    manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
