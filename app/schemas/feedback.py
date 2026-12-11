from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FeedbackScope = Literal["document_chat", "library", "case"]
FeedbackVerdict = Literal["wrong", "helpful"]


class FeedbackCreate(BaseModel):
    scope: FeedbackScope
    verdict: FeedbackVerdict
    question: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=20000)
    comment: str = Field(default="", max_length=2000)
    document_id: int | None = None
    case_id: int | None = None
    source_document_ids: list[int] = Field(default_factory=list, max_length=100)


class FeedbackRead(BaseModel):
    id: int
    scope: FeedbackScope
    verdict: FeedbackVerdict
    question: str
    answer: str
    comment: str
    document_id: int | None
    case_id: int | None
    source_document_ids: list[int]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
