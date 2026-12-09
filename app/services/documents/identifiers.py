"""Kazakhstan IIN/BIN detection with checksum validation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

IDENTIFIER_PATTERN = re.compile(r"(?<!\d)\d{12}(?!\d)")
_WEIGHTS_FIRST = list(range(1, 12))
_WEIGHTS_SECOND = [3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2]


@dataclass(frozen=True)
class Identifier:
    kind: str  # "IIN" (person) or "BIN" (organization)
    number: str
    start: int
    end: int


def check_digit(first_eleven: str) -> int | None:
    """Return the control digit, or None when no valid digit exists for this prefix."""
    digits = [int(char) for char in first_eleven]
    remainder = sum(d * w for d, w in zip(digits, _WEIGHTS_FIRST)) % 11
    if remainder == 10:
        remainder = sum(d * w for d, w in zip(digits, _WEIGHTS_SECOND)) % 11
    return None if remainder == 10 else remainder


def classify(number: str) -> str | None:
    """Return "IIN", "BIN" or None. The control digit must match."""
    if len(number) != 12 or not number.isdigit() or check_digit(number[:11]) != int(number[11]):
        return None
    month = int(number[2:4])
    if number[4] in "456":  # BIN: 5th digit is the legal-entity type
        return "BIN" if 1 <= month <= 12 else None
    century = {"1": 1800, "2": 1800, "3": 1900, "4": 1900, "5": 2000, "6": 2000}.get(number[6])
    if century is None:
        return None
    try:
        date(century + int(number[0:2]), month, int(number[4:6]))
    except ValueError:
        return None
    return "IIN"


def find_identifiers(text: str) -> list[Identifier]:
    found = []
    for match in IDENTIFIER_PATTERN.finditer(text):
        kind = classify(match.group(0))
        if kind:
            found.append(Identifier(kind, match.group(0), match.start(), match.end()))
    return found
