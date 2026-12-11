from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentStatus = Literal["uploaded", "analyzing", "processed", "failed"]
DocumentReviewMode = Literal["quick", "thorough"]
DocumentExtractionQuality = Literal["unknown", "high", "medium", "low"]


class DocumentSummaryRequest(BaseModel):
    consent_to_external_processing: bool = False


class DocumentReviewRequest(DocumentSummaryRequest):
    mode: DocumentReviewMode = "quick"


class DocumentLayoutReviewRequest(BaseModel):
    consent_to_external_image_processing: bool = False


class DocumentRead(BaseModel):
    id: int
    user_id: int
    filename: str
    content_type: str
    size_bytes: int
    status: DocumentStatus
    analysis_progress: dict = Field(default_factory=dict)
    extracted_text: str
    extraction_quality: DocumentExtractionQuality
    extraction_quality_meta: dict = Field(default_factory=dict)
    detected_language: str | None
    language_distribution: dict[str, float] = Field(default_factory=dict)
    word_count: int
    char_count: int
    error_message: str | None
    ai_summary: str
    ai_model: str | None
    ai_error: str | None
    ai_summary_meta: dict = Field(default_factory=dict)
    content_review: str
    content_review_model: str | None
    content_review_error: str | None
    content_review_mode: DocumentReviewMode | None
    content_review_meta: dict = Field(default_factory=dict)
    layout_review: str
    layout_review_model: str | None
    layout_review_error: str | None
    layout_review_meta: dict = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    doc_type: str = "unknown"
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


MAX_TAGS = 12
MAX_TAG_LENGTH = 40


class DocumentUpdate(BaseModel):
    """Rename a document or replace its tags. Omitted fields stay as they are."""

    filename: str | None = Field(default=None, min_length=1, max_length=255)
    tags: list[str] | None = Field(default=None, max_length=50)


class DocumentSearchHit(BaseModel):
    document_id: int
    filename: str
    snippet: str
    match_count: int
