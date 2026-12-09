"""Load the annotated documents in eval/golden and turn their text into chunks like the app does."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path

from app.schemas.case import FactKey
from app.services.documents.chunks import split_text_into_chunks

GOLDEN_DIR = Path(__file__).parent / "golden"
PAGE_BREAK = "\f"
FACT_KEYS: tuple[str, ...] = FactKey.__args__  # type: ignore[attr-defined]


@dataclass(frozen=True)
class GoldTerm:
    key: str
    value: str
    unit: str = ""
    quote: str = ""
    optional: bool = False


@dataclass
class GoldDocument:
    id: str
    case: str
    language: str
    kind: str
    text: str
    tags: list[str] = field(default_factory=list)
    parties: list[dict] = field(default_factory=list)
    terms: list[GoldTerm] = field(default_factory=list)
    source: str = "synthetic"

    @property
    def pages(self) -> list[str]:
        return self.text.split(PAGE_BREAK)

    def required(self, key: str) -> set[str]:
        return {term.value for term in self.terms if term.key == key and not term.optional}

    def acceptable(self, key: str) -> set[str]:
        return {term.value for term in self.terms if term.key == key}


@dataclass(frozen=True)
class EvalChunk:
    chunk_index: int
    page_number: int | None
    text: str
    extraction_method: str = "text"
    extraction_quality: str = "good"
    confidence: float | None = None
    uncertain_region_count: int = 0


def load_document(annotation_path: Path) -> GoldDocument:
    data = json.loads(annotation_path.read_text(encoding="utf-8"))
    # Normalise line endings: a CRLF checkout must yield the same prompts, or replay misses.
    text = annotation_path.with_suffix(".txt").read_text(encoding="utf-8").replace("\r\n", "\n").rstrip("\n")
    unknown = {term["key"] for term in data.get("terms", [])} - set(FACT_KEYS)
    if unknown:
        raise ValueError(f"{annotation_path.name}: unknown term keys {sorted(unknown)}")
    return GoldDocument(
        id=data["id"], case=data["case"], language=data["language"], kind=data.get("kind", ""),
        text=text, tags=list(data.get("tags", [])), parties=list(data.get("parties", [])),
        terms=[GoldTerm(
            key=term["key"], value=str(term["value"]), unit=term.get("unit", ""),
            quote=term.get("quote", ""), optional=bool(term.get("optional", False)),
        ) for term in data.get("terms", [])],
        source=data.get("source", "synthetic"),
    )


def load_golden(directory: Path = GOLDEN_DIR, only: set[str] | None = None) -> list[GoldDocument]:
    documents = [load_document(path) for path in sorted(directory.glob("*.json"))]
    if only:
        documents = [document for document in documents if document.id in only]
    return documents


def document_chunks(document: GoldDocument) -> list[EvalChunk]:
    """Same splitting as the upload pipeline: per page, CHUNK_MAX_CHARS with overlap."""
    chunks: list[EvalChunk] = []
    for page_number, page in enumerate(document.pages, start=1):
        for text in split_text_into_chunks(page):
            chunks.append(EvalChunk(chunk_index=len(chunks), page_number=page_number, text=text))
    return chunks
