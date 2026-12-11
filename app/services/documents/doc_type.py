"""Document type from the title: contract, addendum, act, invoice, power of attorney, claim.

Only the first lines are read (the title), the body of a contract mentions acts and invoices
all the time. Russian, Kazakh and English titles. Returns "other" when nothing matches and
"unknown" when there is no text yet (not processed, or a scan that OCR could not read).
"""

from __future__ import annotations

import re

DOCUMENT_TYPES = ("contract", "addendum", "act", "invoice", "power_of_attorney", "claim", "other", "unknown")

_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("addendum", re.compile(r"дополнительн\w* соглашени|допсоглашени|қосымша келісім|addendum|amendment", re.I)),
    ("invoice", re.compile(r"\bсч[её]т\w*(?:-фактур\w*)?\b|\bшот\w*|\binvoice\b", re.I)),
    ("act", re.compile(r"\bакт\b|\bактісі\b|\bакт\w* (?:выполненных|при[её]м|сверки)|\bcertificate of completion\b|\bacceptance certificate\b", re.I)),
    ("power_of_attorney", re.compile(r"доверенност|сенімхат|power of attorney", re.I)),
    ("claim", re.compile(r"претензи|исков\w* заявлени|\bталап-арыз|\bнаразылық|\bclaim\b|statement of claim", re.I)),
    ("contract", re.compile(r"договор|соглашени|контракт|\bшарт\w*|келісім|contract|agreement", re.I)),
]


def document_type(text: str | None) -> str:
    if not text or not text.strip():
        return "unknown"
    # The first title-like line decides: "Счет № 7 / Договор № 15" is an invoice,
    # "Договор поставки / Оплата по счету ..." is a contract.
    lines = [line.strip()[:200] for line in text.splitlines() if line.strip()][:3]
    for line in lines:
        for name, pattern in _RULES:
            if pattern.search(line):
                return name
    return "other"
