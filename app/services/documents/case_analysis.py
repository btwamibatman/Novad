"""Build the case overview (participants, timeline, contradictions) from stored data."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from app.schemas.case import (
    DATE_KEYS, FACT_LABELS, CaseDeadline, CaseDocumentRef, CaseFactRead, CaseParty,
    Contradiction, ContradictionValue, TimelineEntry,
)
from app.services.documents.identifiers import find_identifiers


def fact_reliable(fact) -> bool:
    return bool(fact.text_matched and fact.value_checked)


def build_parties(chunks_by_document: dict[int, list], filenames: dict[int, str]) -> list[CaseParty]:
    """Group validated IIN/BIN numbers across all documents of the case."""
    seen: dict[tuple[str, str], CaseParty] = {}
    for document_id, chunks in chunks_by_document.items():
        for chunk in chunks:
            for item in find_identifiers(chunk.text):
                party = seen.get((item.kind, item.number))
                if party is None:
                    context = " ".join(chunk.text[max(0, item.start - 50): item.end + 20].split())
                    party = seen[(item.kind, item.number)] = CaseParty(
                        kind=item.kind, number=item.number, context=context, documents=[]
                    )
                if all(ref.document_id != document_id for ref in party.documents):
                    party.documents.append(CaseDocumentRef(
                        document_id=document_id, filename=filenames[document_id], page=chunk.page_number
                    ))
    return sorted(seen.values(), key=lambda party: (-len(party.documents), party.number))


def build_contradictions(facts: list, filenames: dict[int, str]) -> list[Contradiction]:
    """Same term, different value, in different documents. Only verified facts take part."""
    by_key: dict[str, list] = defaultdict(list)
    for fact in facts:
        if fact_reliable(fact):
            by_key[fact.key].append(fact)
    contradictions = []
    for key, items in by_key.items():
        if len({fact.document_id for fact in items}) < 2:
            continue
        if len({(fact.value, fact.unit.casefold()) for fact in items}) < 2:
            continue
        contradictions.append(Contradiction(key=key, label=FACT_LABELS.get(key, key), values=[
            ContradictionValue(
                value=fact.value, unit=fact.unit, document_id=fact.document_id,
                document_name=filenames[fact.document_id], page=fact.page, quote=fact.quote,
            ) for fact in sorted(items, key=lambda f: (f.document_id, f.id))
        ]))
    return sorted(contradictions, key=lambda item: item.key)


def build_timeline(facts: list, filenames: dict[int, str]) -> list[TimelineEntry]:
    entries = [
        TimelineEntry(
            date=fact.value, key=fact.key, label=FACT_LABELS.get(fact.key, fact.key),
            document_id=fact.document_id, document_name=filenames[fact.document_id],
            page=fact.page, quote=fact.quote,
        )
        for fact in facts if fact.key in DATE_KEYS and fact_reliable(fact)
    ]
    return sorted(entries, key=lambda entry: (entry.date, entry.document_id))


def fact_read(fact, filenames: dict[int, str]) -> CaseFactRead:
    return CaseFactRead(
        id=fact.id, document_id=fact.document_id, document_name=filenames[fact.document_id],
        key=fact.key, label=FACT_LABELS.get(fact.key, fact.key), value=fact.value, unit=fact.unit,
        quote=fact.quote, page=fact.page, reliable=fact_reliable(fact),
        manual=bool(getattr(fact, "manual", False)),
    )


def build_deadlines(rows: list[tuple], today: date) -> list[CaseDeadline]:
    """Build sorted deadlines from `(CaseFact, case_name, document_name)` tuples."""
    deadlines: list[CaseDeadline] = []
    for fact, case_name, document_name in rows:
        if fact.key not in {"due_date", "delivery_date"} or not fact_reliable(fact):
            continue
        try:
            due = date.fromisoformat(fact.value)
        except ValueError:
            continue
        days = (due - today).days
        status = "overdue" if days < 0 else ("soon" if days <= 7 else "later")
        deadlines.append(CaseDeadline(
            case_id=fact.case_id,
            case_name=case_name,
            document_id=fact.document_id,
            document_name=document_name,
            key=fact.key,
            label=FACT_LABELS.get(fact.key, fact.key),
            date=due.isoformat(),
            status=status,
            days_remaining=days,
            page=fact.page,
            quote=fact.quote,
        ))
    deadlines.sort(key=lambda d: (d.date, d.case_id, d.document_id))
    return deadlines
