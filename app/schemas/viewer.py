from pydantic import BaseModel, Field


class DocumentPageText(BaseModel):
    page: int
    text: str


class DocumentPages(BaseModel):
    document_id: int
    page_count: int
    pages: list[DocumentPageText]


class LocateQuoteRequest(BaseModel):
    quote: str = Field(min_length=1, max_length=4000)
    page: int | None = Field(default=None, ge=1)


class LocateQuoteResponse(BaseModel):
    page: int | None
    matched: bool
    rects: list[list[float]]
