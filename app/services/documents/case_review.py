"""Cross-document deterministic review for a case (no AI required)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import re

from app.schemas.case import CaseReviewFinding
from app.services.ai.term_values import dates_in, digit_numbers
from app.services.documents.contract_review import (
    ADDENDUM_TITLE,
    CONTRACT_TITLE,
    NOT_A_CONTRACT,
    SEVERITY_ORDER,
    document_kind,
)
from app.services.documents.identifiers import find_identifiers

_CONTRACT_NUMBER_RE = re.compile(
    r"(?:договор\w*|контракт\w*|шарт\w*)(?:\s+[а-яәғқңөұүһіa-z]+){0,3}\s*(?:№|N|#)\s*([A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9/_-]{0,30})",
    re.IGNORECASE,
)
_CONTRACT_REF_RE = re.compile(
    r"(?:к\s+договор\w*|по\s+договор\w*|договор\w*|к\s+контракт\w*|шартқ?а|шарт)(?:\s+[а-яәғқңөұүһіa-z]+){0,3}\s*(?:№|N|#)\s*([A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9/_-]{0,30})",
    re.IGNORECASE,
)
_TOTAL_LINE_RE = re.compile(
    r"(?:итого|всего|к\s+оплате|цена\s+договора|общая\s+стоимость|сумма\s+договора|составляет|барлығы|төлеуге|жалпы\s+сомасы|құны|құрайды|сумма|сомасы)",
    re.IGNORECASE,
)
_EXCLUDE_AMOUNT_RE = re.compile(r"(?:ндс|ққс|vat|пен[яию]|штраф|өсімпұл|айыппұл|неустойк)", re.IGNORECASE)
_BANK_RE = re.compile(r"банк|bank", re.IGNORECASE)  # not ИИК/БИК: they sit next to the party's own BIN
_DEADLINE_CUE_RE = re.compile(r"(?:не\s+позднее|действует\s+до|срок\s+до|дейін|кешіктірмей)", re.IGNORECASE)


@dataclass
class _DocText:
    document_id: int
    filename: str
    chunks: list
    full_text: str
    kind: str  # "contract" | "invoice_or_act" | "addendum" | "other"


def _classify_doc(document_id: int, filename: str, chunks: list) -> _DocText:
    ordered = sorted(chunks, key=lambda c: c.chunk_index)
    full_text = "\n".join(c.text for c in ordered)
    head = full_text[:400]
    first_line = head.split("\n", 1)[0] if head else ""
    base_kind = document_kind(full_text)
    if base_kind == "contract":
        kind = "contract"
    elif NOT_A_CONTRACT.search(first_line) or (NOT_A_CONTRACT.search(head) and not CONTRACT_TITLE.search(first_line)):
        kind = "invoice_or_act"
    elif ADDENDUM_TITLE.search(head):
        kind = "addendum"
    else:
        kind = "other"
    return _DocText(document_id=document_id, filename=filename, chunks=ordered, full_text=full_text, kind=kind)


def _extract_header_number(doc: _DocText) -> tuple[str, str, int | None] | None:
    for chunk in doc.chunks:
        lines = [ln.strip() for ln in chunk.text.splitlines() if ln.strip()][:10]
        for line in lines:
            match = _CONTRACT_NUMBER_RE.search(line)
            if match:
                return match.group(1).strip(), line, chunk.page_number
        break
    return None


def _extract_header_date(doc: _DocText) -> tuple[date, str, int | None] | None:
    for chunk in doc.chunks:
        lines = [ln.strip() for ln in chunk.text.splitlines() if ln.strip()][:10]
        for line in lines:
            if _DEADLINE_CUE_RE.search(line):
                continue
            found = dates_in(line)
            if found:
                return found[0], line, chunk.page_number
        break
    return None


def _extract_total_amount(doc: _DocText) -> tuple[Decimal, str, int | None] | None:
    best: tuple[Decimal, str, int | None] | None = None
    for chunk in doc.chunks:
        for raw_line in chunk.text.splitlines():
            line = " ".join(raw_line.split())
            if not line or not _TOTAL_LINE_RE.search(line) or _EXCLUDE_AMOUNT_RE.search(line):
                continue
            nums = [n for n in digit_numbers(line) if n >= Decimal("100")]
            if not nums:
                continue
            val = max(nums)
            if best is None or val > best[0]:
                best = (val, line, chunk.page_number)
    return best


def _extract_identifiers(doc: _DocText) -> list[tuple[str, str, str, int | None]]:
    found = []
    seen = set()
    for chunk in doc.chunks:
        for item in find_identifiers(chunk.text):
            if item.number in seen:
                continue
            seen.add(item.number)
            ctx = " ".join(chunk.text[max(0, item.start - 40) : item.end + 20].split())
            found.append((item.kind, item.number, ctx, chunk.page_number))
    return found


def review_case_documents(chunks_by_document: dict[int, list], filenames: dict[int, str]) -> list[CaseReviewFinding]:
    """Run deterministic cross-document checks across all documents in a case."""
    docs = [
        _classify_doc(doc_id, filenames.get(doc_id, f"doc-{doc_id}"), chunks)
        for doc_id, chunks in chunks_by_document.items()
        if chunks
    ]
    contracts = [d for d in docs if d.kind == "contract"]
    if not contracts:
        return []

    secondaries = [d for d in docs if d.kind != "contract"]
    if not secondaries:
        return []

    findings: list[CaseReviewFinding] = []

    contract_totals = [(d, _extract_total_amount(d)) for d in contracts]
    contract_totals = [(d, t) for d, t in contract_totals if t is not None]
    contract_ids_map = {d.document_id: _extract_identifiers(d) for d in contracts}
    all_contract_numbers = {item[1] for items in contract_ids_map.values() for item in items}
    first_contract_with_id = next(((d, items[0]) for d in contracts for items in [contract_ids_map[d.document_id]] if items), None)

    contract_numbers = [(d, _extract_header_number(d)) for d in contracts]
    contract_numbers = [(d, n) for d, n in contract_numbers if n is not None]
    contract_dates = [(d, _extract_header_date(d)) for d in contracts]
    contract_dates = [(d, dt) for d, dt in contract_dates if dt is not None]

    for sec in secondaries:
        # (a) Invoice/act amount exceeds contract amount
        if sec.kind == "invoice_or_act" and contract_totals:
            sec_total = _extract_total_amount(sec)
            if sec_total is not None:
                sec_val, sec_quote, sec_page = sec_total
                max_contract_doc, (c_val, c_quote, c_page) = max(contract_totals, key=lambda pair: pair[1][0])
                if sec_val > c_val:
                    findings.append(CaseReviewFinding(
                        code="invoice_exceeds_contract",
                        severity="high",
                        primary_document_id=max_contract_doc.document_id,
                        primary_document_name=max_contract_doc.filename,
                        primary_page=c_page,
                        primary_quote=c_quote,
                        secondary_document_id=sec.document_id,
                        secondary_document_name=sec.filename,
                        secondary_page=sec_page,
                        secondary_quote=sec_quote,
                        params={
                            "invoice_amount": f"{sec_val.normalize():f}",
                            "contract_amount": f"{c_val.normalize():f}",
                        },
                    ))

        # (b) BIN/IIN in invoice/act not present in contract
        if sec.kind == "invoice_or_act" and all_contract_numbers and first_contract_with_id is not None:
            c_doc, (_, _, c_ctx, c_page) = first_contract_with_id
            for kind, number, sec_ctx, sec_page in _extract_identifiers(sec):
                # the bank's BIN in payment details is not a party to the deal
                if number not in all_contract_numbers and not _BANK_RE.search(sec_ctx):
                    findings.append(CaseReviewFinding(
                        code="unknown_party_in_secondary",
                        severity="high",
                        primary_document_id=c_doc.document_id,
                        primary_document_name=c_doc.filename,
                        primary_page=c_page,
                        primary_quote=c_ctx,
                        secondary_document_id=sec.document_id,
                        secondary_document_name=sec.filename,
                        secondary_page=sec_page,
                        secondary_quote=sec_ctx,
                        params={"number": number, "kind": kind},
                    ))

        # (c) & (d) Contract number / date mismatch in references
        for chunk in sec.chunks:
            for raw_line in chunk.text.splitlines():
                line = " ".join(raw_line.split())
                if not line:
                    continue
                ref_match = _CONTRACT_REF_RE.search(line)
                if not ref_match:
                    continue
                ref_num = ref_match.group(1).strip()
                if contract_numbers and not any(n[0].casefold() == ref_num.casefold() for _, n in contract_numbers):
                    c_doc, (c_num, c_quote, c_page) = contract_numbers[0]
                    findings.append(CaseReviewFinding(
                        code="contract_number_mismatch",
                        severity="high",
                        primary_document_id=c_doc.document_id,
                        primary_document_name=c_doc.filename,
                        primary_page=c_page,
                        primary_quote=c_quote,
                        secondary_document_id=sec.document_id,
                        secondary_document_name=sec.filename,
                        secondary_page=chunk.page_number,
                        secondary_quote=line,
                        params={"expected": c_num, "found": ref_num},
                    ))
                ref_dates = dates_in(line[ref_match.start() : ref_match.end() + 45])
                if ref_dates and contract_dates:
                    ref_date = ref_dates[0]
                    if not any(dt[0] == ref_date for _, dt in contract_dates):
                        c_doc, (c_date, c_quote, c_page) = contract_dates[0]
                        findings.append(CaseReviewFinding(
                            code="contract_date_mismatch",
                            severity="medium",
                            primary_document_id=c_doc.document_id,
                            primary_document_name=c_doc.filename,
                            primary_page=c_page,
                            primary_quote=c_quote,
                            secondary_document_id=sec.document_id,
                            secondary_document_name=sec.filename,
                            secondary_page=chunk.page_number,
                            secondary_quote=line,
                            params={"expected": c_date.isoformat(), "found": ref_date.isoformat()},
                        ))

    # an act citing the wrong contract number on several lines is one problem, not several
    unique: dict[tuple, CaseReviewFinding] = {}
    for f in findings:
        unique.setdefault((f.code, f.secondary_document_id, tuple(sorted(f.params.items()))), f)
    findings = list(unique.values())
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.secondary_document_id, f.code))
    return findings
