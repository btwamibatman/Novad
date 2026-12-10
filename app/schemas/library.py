from pydantic import BaseModel, Field, field_validator

from app.schemas.ai_chat import AIChatMessage, AIChatResponse


class LibraryAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    history: list[AIChatMessage] = Field(default_factory=list, max_length=12)
    document_ids: list[int] | None = Field(default=None, max_length=50)
    pseudonymize: bool = False

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Question is required")
        return stripped


class LibrarySource(BaseModel):
    document_id: int
    filename: str
    chunks_used: int = Field(ge=0)


class LibraryAskResponse(AIChatResponse):
    sources: list[LibrarySource] = Field(default_factory=list)
    documents_searched: int = 0
    documents_total: int = 0


class PseudonymizedDocument(BaseModel):
    document_id: int
    filename: str
    text: str
    mapping: dict[str, str]
    entity_count: int
    categories: dict[str, int]


class RestoreRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    mapping: dict[str, str] = Field(max_length=2000)

    @field_validator("mapping")
    @classmethod
    def limit_values(cls, value: dict[str, str]) -> dict[str, str]:
        if any(len(token) > 64 or len(original) > 500 for token, original in value.items()):
            raise ValueError("Mapping entries are too long")
        return value


class RestoredText(BaseModel):
    text: str
    restored_count: int
