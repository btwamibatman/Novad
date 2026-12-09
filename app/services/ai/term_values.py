"""Parse dates, amounts and units the way they are written in ru/kk contracts.

Used to normalise the model's values and to check that a value really occurs in its quote,
including numbers written in words ("тридцати", "екі миллион төрт жүз мың").
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata

_MONTHS = [
    # (regex on a lower-cased token, month). Kazakh tokens carry case suffixes: "ақпандағы", "қазанға".
    (r"январ\w*|қаңтар\w*|january|jan", 1), (r"феврал\w*|ақпан\w*|february|feb", 2),
    (r"март\w*|наурыз\w*|march|mar", 3), (r"апрел\w*|сәуір\w*|april|apr", 4),
    (r"ма[йяе]|мамыр\w*|may", 5), (r"июн\w*|маусым\w*|june|jun", 6), (r"июл\w*|шілде\w*|july|jul", 7),
    (r"август\w*|тамыз\w*|august|aug", 8), (r"сентябр\w*|қыркүйек\w*|september|sept?", 9),
    (r"октябр\w*|қазан\w*|october|oct", 10), (r"ноябр\w*|қараша\w*|november|nov", 11),
    (r"декабр\w*|желтоқсан\w*|december|dec", 12),
]
_MONTH_PATTERNS = [(re.compile(pattern), month) for pattern, month in _MONTHS]
_NUMERIC_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)|(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?!\d)")
_WORD = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)

# Cardinal numbers, ru (all cases that occur in contracts) and kk. Matched against whole tokens.
_NUMBER_WORDS: list[tuple[str, int, str]] = [
    # ru hundreds
    (r"сто|ста", 100, "add"), (r"двести|двухсот", 200, "add"), (r"триста|трехсот|трёхсот", 300, "add"),
    (r"четыреста|четырехсот|четырёхсот", 400, "add"), (r"пятьсот|пятисот", 500, "add"),
    (r"шестьсот|шестисот", 600, "add"), (r"семьсот|семисот", 700, "add"),
    (r"восемьсот|восьмисот", 800, "add"), (r"девятьсот|девятисот", 900, "add"),
    # ru tens and teens
    (r"двадцат\w*", 20, "add"), (r"тридцат\w*", 30, "add"), (r"сорок|сорока", 40, "add"),
    (r"пятьдесят|пятидесят\w*", 50, "add"), (r"шестьдесят|шестидесят\w*", 60, "add"),
    (r"семьдесят|семидесят\w*", 70, "add"), (r"восемьдесят|восьмидесят\w*", 80, "add"),
    (r"девяносто|девяноста", 90, "add"), (r"десят[ьи]|десятью", 10, "add"),
    (r"одиннадцат\w*", 11, "add"), (r"двенадцат\w*", 12, "add"), (r"тринадцат\w*", 13, "add"),
    (r"четырнадцат\w*", 14, "add"), (r"пятнадцат\w*", 15, "add"), (r"шестнадцат\w*", 16, "add"),
    (r"семнадцат\w*", 17, "add"), (r"восемнадцат\w*", 18, "add"), (r"девятнадцат\w*", 19, "add"),
    # ru units
    (r"один|одна|одно|одного|одной|одну|одним", 1, "add"), (r"два|две|двух|двум", 2, "add"),
    (r"три|трех|трёх|трем|трём", 3, "add"), (r"четыре|четырех|четырёх", 4, "add"),
    (r"пять|пяти|пятью", 5, "add"), (r"шесть|шести", 6, "add"), (r"семь|семи", 7, "add"),
    (r"восемь|восьми", 8, "add"), (r"девять|девяти", 9, "add"), (r"ноль|нуля", 0, "add"),
    # ru scales
    (r"тысяч[аиу]?|тысячами|тысячам", 1000, "scale"), (r"миллион\w*", 1_000_000, "scale"),
    (r"миллиард\w*", 1_000_000_000, "scale"),
    # kk
    (r"бір", 1, "add"), (r"екі", 2, "add"), (r"үш", 3, "add"), (r"төрт", 4, "add"), (r"бес", 5, "add"),
    (r"алты", 6, "add"), (r"жеті", 7, "add"), (r"сегіз", 8, "add"), (r"тоғыз", 9, "add"),
    (r"он", 10, "add"), (r"жиырма", 20, "add"), (r"отыз", 30, "add"), (r"қырық", 40, "add"),
    (r"елу", 50, "add"), (r"алпыс", 60, "add"), (r"жетпіс", 70, "add"), (r"сексен", 80, "add"),
    (r"тоқсан", 90, "add"), (r"жүз", 100, "hundred"),
    (r"мың(?:ға|нан|ды|ның|ы)?", 1000, "scale"),
]
_NUMBER_PATTERNS = [(re.compile(pattern), value, kind) for pattern, value, kind in _NUMBER_WORDS]
_FRACTION = re.compile(r"(десят|сот|тысячн)(?:ая|ых|ой|ую)")
_FRACTION_DIVISOR = {"десят": 10, "сот": 100, "тысячн": 1000}
_CURRENCY = {
    "KZT": re.compile(r"тенге|теңге|тг\.?|kzt|₸", re.IGNORECASE),
    "USD": re.compile(r"usd|доллар|\$", re.IGNORECASE),
    "EUR": re.compile(r"eur|евро|€", re.IGNORECASE),
    "RUB": re.compile(r"rub|рубл", re.IGNORECASE),
}


def _clean(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace(" ", " ").replace(" ", " ")


def _match_word(token: str) -> tuple[int, str] | None:
    token = token.lower().replace("ё", "е") if token not in {"трёх", "трём", "четырёх"} else token.lower()
    for pattern, value, kind in _NUMBER_PATTERNS:
        if pattern.fullmatch(token):
            return value, kind
    return None


def words_to_numbers(text: str) -> list[Decimal]:
    """Every number written in words in `text`, e.g. "один миллион двести тысяч" -> 1200000."""
    found: list[Decimal] = []
    total = current = 0
    active = False
    tokens = _WORD.findall(_clean(text).lower())

    def flush():
        nonlocal total, current, active
        if active:
            found.append(Decimal(total + current))
        total = current = 0
        active = False

    index = 0
    while index < len(tokens):
        token = tokens[index]
        # "ноль целых одна десятая" / "одна десятая" -> fractions
        if token == "целых" and active:
            whole = total + current
            numerator = _match_word(tokens[index + 1]) if index + 1 < len(tokens) else None
            fraction = _FRACTION.fullmatch(tokens[index + 2]) if index + 2 < len(tokens) else None
            if numerator and fraction:
                found.append(Decimal(whole) + Decimal(numerator[0]) / _FRACTION_DIVISOR[fraction.group(1)])
                total = current = 0
                active = False
                index += 3
                continue
        fraction = _FRACTION.fullmatch(token)
        if fraction and active and total == 0:
            found.append(Decimal(current) / _FRACTION_DIVISOR[fraction.group(1)])
            current, active = 0, False
            index += 1
            continue
        matched = _match_word(token)
        if matched is None:
            flush()
        else:
            value, kind = matched
            if kind == "scale":
                total += (current or 1) * value
                current = 0
            elif kind == "hundred":
                current = (current or 1) * value
            else:
                current += value
            active = True
        index += 1
    flush()
    return found


def digit_numbers(text: str) -> list[Decimal]:
    """Numbers written with digits: "1 250 000,00", "1.250.000,00", "300 000-00", "0.1 %", "87 500.00"."""
    text = _clean(text)
    found = []
    for match in re.finditer(r"\d[\d ]*(?:[.,]\d+)*(?:-\d{2}(?!\d))?", text):
        raw = match.group(0).strip()
        kopecks = re.search(r"-(\d{2})$", raw)
        if kopecks:
            raw = raw[: kopecks.start()] + "." + kopecks.group(1)
        raw = raw.replace(" ", "")
        if raw.count(",") + raw.count(".") > 1:
            # Several separators: the last one is decimal when followed by exactly 1-2 digits.
            last = max(raw.rfind(","), raw.rfind("."))
            tail = raw[last + 1:]
            head = re.sub(r"[.,]", "", raw[:last])
            raw = f"{head}.{tail}" if len(tail) in (1, 2) else head + tail
        elif "," in raw:
            raw = raw.replace(",", ".")
        elif raw.count(".") == 1 and len(raw.split(".")[1]) == 3 and len(raw.split(".")[0]) <= 3 and raw[0] != "0":
            raw = raw.replace(".", "")  # "1.250" as a thousands separator
        try:
            found.append(Decimal(raw))
        except InvalidOperation:
            continue
    return found


def parse_number(value: str) -> Decimal | None:
    """The single number a model value stands for: digits first, words when there are no digits."""
    without_brackets = re.sub(r"\([^)]*\)", " ", _clean(value))
    numbers = digit_numbers(without_brackets)
    if numbers:
        return numbers[0]
    words = words_to_numbers(value)
    return words[0] if words else None


def format_number(number: Decimal) -> str:
    return f"{number.normalize():f}"


def _month(token: str) -> int | None:
    for pattern, month in _MONTH_PATTERNS:
        if pattern.fullmatch(token):
            return month
    return None


def dates_in(text: str) -> list[date]:
    """All dates in `text`: ISO, dd.mm.yyyy, dd.mm.yy, "«15» марта 2024 г.", "2024 жылғы 5 ақпан"."""
    text = _clean(text).lower()
    found = []
    for match in _NUMERIC_DATE.finditer(text):
        if match.group(1):
            year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
        else:
            day, month, year = int(match.group(4)), int(match.group(5)), int(match.group(6))
            if year < 100:
                year += 2000
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue
    tokens = [(m.group(0), m.start()) for m in _WORD.finditer(text)]
    for position, (token, _) in enumerate(tokens):
        month = _month(token)
        if month is None:
            continue
        window = [t for t, _ in tokens[max(0, position - 3): position + 4] if t.isdigit()]
        years = [int(t) for t in window if len(t) == 4 and 1990 <= int(t) <= 2100]
        days = [int(t) for t in window if len(t) <= 2 and 1 <= int(t) <= 31]
        if years and days:
            # ru: "15 марта 2024"; kk: "2024 жылғы 5 ақпан": the day is the number next to the month.
            before = tokens[position - 1][0] if position else ""
            after = tokens[position + 1][0] if position + 1 < len(tokens) else ""
            day = int(before) if before.isdigit() and len(before) <= 2 else (
                int(after) if after.isdigit() and len(after) <= 2 else days[0])
            try:
                found.append(date(years[0], month, day))
            except ValueError:
                continue
    return found


def parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        found = dates_in(value)
        return found[0] if found else None


def normalize_unit(key: str, unit: str) -> str:
    if key in {"contract_date", "due_date", "delivery_date"}:
        return ""
    if key == "payment_term_days":
        return "days"
    if key == "penalty_rate_percent_per_day":
        return "%"
    for code, pattern in _CURRENCY.items():
        if pattern.search(unit):
            return code
    return unit.strip()
