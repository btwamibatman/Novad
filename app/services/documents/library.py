"""Scope a question to all processed documents that belong to one user."""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_chunk import DocumentChunk

MAX_LIBRARY_DOCUMENTS = 50
MAX_LIBRARY_CHUNKS = 4000
LIBRARY_TOP_K = 8
LIBRARY_MAX_PER_DOCUMENT = 3


@dataclass(frozen=True)
class LibraryChunk:
    """A chunk with a library-wide unique index, so citations stay unambiguous."""

    chunk_index: int
    page_number: int | None
    text: str
    extraction_method: str
    extraction_quality: str
    confidence: float | None
    uncertain_region_count: int
    document_id: int
    document_ref: int  # Neutral "doc N" label shown to the model instead of the filename.


@dataclass
class LibraryScope:
    chunks: list[LibraryChunk] = field(default_factory=list)
    filenames: dict[int, str] = field(default_factory=dict)  # document_id -> filename
    documents_total: int = 0
    limitations: list[str] = field(default_factory=list)


def load_library_chunks(
    db: Session,
    user_id: int,
    *,
    document_ids: list[int] | None = None,
    max_documents: int = MAX_LIBRARY_DOCUMENTS,
    max_chunks: int = MAX_LIBRARY_CHUNKS,
) -> LibraryScope:
    # The owner filter is applied in SQL for every query: other users' rows are never loaded.
    stmt = select(Document.id, Document.filename).where(
        Document.user_id == user_id, Document.status == "processed"
    )
    if document_ids:
        stmt = stmt.where(Document.id.in_(document_ids))
    rows = db.execute(stmt.order_by(Document.created_at.desc(), Document.id.desc())).all()
    scope = LibraryScope(documents_total=len(rows))
    if len(rows) > max_documents:
        scope.limitations.append(
            f"Поиск выполнен по {max_documents} последним документам из {len(rows)}."
        )
        rows = rows[:max_documents]
    if not rows:
        return scope

    names = {row.id: row.filename for row in rows}
    by_document: dict[int, list[DocumentChunk]] = {doc_id: [] for doc_id in names}
    chunk_rows = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id.in_(list(names)))
        .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
    ).all()
    for chunk in chunk_rows:
        by_document[chunk.document_id].append(chunk)

    index, ref = 0, 0
    for doc_id in names:
        document_chunks = by_document[doc_id]
        if not document_chunks:
            continue
        ref += 1
        scope.filenames[doc_id] = names[doc_id]
        for chunk in document_chunks:
            if index >= max_chunks:
                scope.limitations.append("Библиотека слишком велика: часть фрагментов не учтена.")
                return scope
            scope.chunks.append(LibraryChunk(
                chunk_index=index, page_number=chunk.page_number, text=chunk.text,
                extraction_method=chunk.extraction_method,
                extraction_quality=chunk.extraction_quality, confidence=chunk.confidence,
                uncertain_region_count=chunk.uncertain_region_count,
                document_id=doc_id, document_ref=ref,
            ))
            index += 1
    return scope
