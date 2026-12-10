from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

FactKey = Literal[
    "contract_date", "payment_term_days", "total_amount",
    "due_date", "delivery_date", "penalty_rate_percent_per_day",
]
FACT_LABELS: dict[str, str] = {
    "contract_date": "Дата договора",
    "payment_term_days": "Срок оплаты (дней)",
    "total_amount": "Сумма",
    "due_date": "Срок исполнения / оплаты",
    "delivery_date": "Срок поставки",
    "penalty_rate_percent_per_day": "Неустойка (% в день)",
}
DATE_KEYS = {"contract_date", "due_date", "delivery_date"}


class ModelFact(BaseModel):
    """What the local model is asked to return for one term."""

    key: FactKey
    value: str = Field(max_length=60)
    unit: str = Field(default="", max_length=20)
    chunk_index: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=400)


class ModelFacts(BaseModel):
    facts: list[ModelFact] = Field(default_factory=list, max_length=30)


class CaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Name is required")
        return stripped


class CaseDocumentAdd(BaseModel):
    document_id: int


class CaseSummary(BaseModel):
    id: int
    name: str
    documents_count: int
    created_at: datetime


class CaseDocumentRead(BaseModel):
    document_id: int
    filename: str
    status: str
    facts_extracted: bool
    extract_status: Literal["none", "pending", "running", "done", "failed"] = "none"
    extract_progress: int = 0
    extract_error: str | None = None


class CaseRename(CaseCreate):
    pass


class CaseFactWrite(BaseModel):
    """A term entered or corrected by the lawyer."""

    document_id: int
    key: FactKey
    value: str = Field(min_length=1, max_length=60)
    unit: str = Field(default="", max_length=20)
    page: int | None = Field(default=None, ge=1)
    note: str = Field(default="", max_length=400)

    @field_validator("value")
    @classmethod
    def check_value(cls, value: str, info) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value is required")
        return value


class CaseFactRead(BaseModel):
    id: int
    document_id: int
    document_name: str
    key: str
    label: str
    value: str
    unit: str
    quote: str
    page: int | None
    reliable: bool  # quote found in the document AND the value appears in the quote
    manual: bool = False  # entered by the lawyer


class CaseDocumentRef(BaseModel):
    document_id: int
    filename: str
    page: int | None = None


class CaseParty(BaseModel):
    kind: Literal["IIN", "BIN"]
    number: str
    context: str
    documents: list[CaseDocumentRef]


class TimelineEntry(BaseModel):
    date: str
    key: str
    label: str
    document_id: int
    document_name: str
    page: int | None
    quote: str


class ContradictionValue(BaseModel):
    value: str
    unit: str
    document_id: int
    document_name: str
    page: int | None
    quote: str


class Contradiction(BaseModel):
    key: str
    label: str
    values: list[ContradictionValue]


class CaseDetail(BaseModel):
    id: int
    name: str
    created_at: datetime
    documents: list[CaseDocumentRead]
    parties: list[CaseParty]
    facts: list[CaseFactRead]
    timeline: list[TimelineEntry]
    contradictions: list[Contradiction]


class CaseReviewFinding(BaseModel):
    code: Literal[
        "invoice_exceeds_contract",
        "unknown_party_in_secondary",
        "contract_number_mismatch",
        "contract_date_mismatch",
    ]
    severity: Literal["high", "medium", "low"]
    primary_document_id: int
    primary_document_name: str
    primary_page: int | None
    primary_quote: str
    secondary_document_id: int
    secondary_document_name: str
    secondary_page: int | None
    secondary_quote: str
    params: dict[str, str]


class CaseReview(BaseModel):
    case_id: int
    findings: list[CaseReviewFinding]


class CaseDeadline(BaseModel):
    case_id: int
    case_name: str
    document_id: int
    document_name: str
    key: Literal["due_date", "delivery_date"]
    label: str
    date: str
    status: Literal["overdue", "soon", "later"]
    days_remaining: int
    page: int | None
    quote: str
