from typing import Literal

from pydantic import BaseModel


class ReviewFinding(BaseModel):
    code: Literal[
        "amount_words_mismatch", "invalid_identifier", "invalid_date", "vat_mismatch",
        "high_daily_penalty", "uncapped_penalty", "two_digit_year", "missing_section",
        "deadline_before_contract", "table_total_mismatch", "party_identifier_conflict",
    ]
    severity: Literal["high", "medium", "low"]
    quote: str  # exact document text the finding is about; empty for a missing section
    page: int | None
    params: dict[str, str]


class ContractReview(BaseModel):
    document_id: int
    kind: Literal["contract", "addendum", "other"]
    findings: list[ReviewFinding]
    checks: list[str]  # what was checked, so "no findings" is not read as "no risks at all"
