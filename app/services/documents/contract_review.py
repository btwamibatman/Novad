"""Pre-signing review of a contract: deterministic checks that need no AI model.

Every finding quotes the exact text it is about, so the user can check it in one glance.
The checks are deliberately conservative: a missed problem is better than a false alarm
that teaches users to ignore the panel.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
import re

from app.services.ai.term_values import dates_in, digit_numbers, words_to_numbers
from app.services.documents.identifiers import classify

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
CONTRACT_TITLE = re.compile(r"договор|соглашени|контракт|шарт|келісім|contract|agreement", re.IGNORECASE)
ADDENDUM_TITLE = re.compile(r"дополнительное соглашение|допсоглашение|қосымша келісім|addendum|amendment", re.IGNORECASE)
NOT_A_CONTRACT = re.compile(r"\b(?:акт|сч[её]т|счет-фактура|накладная|шот\w*|актісі|invoice)\b", re.IGNORECASE)

_AMOUNT = r"\d{1,3}(?:[  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_DIGITS_WITH_WORDS = re.compile(rf"(?<![\d.,])({_AMOUNT})\s*%?\s*\(([^()\d]{{3,160}})\)")
_IDENTIFIER = re.compile(r"\b(ИИН|БИН|БСН|ЖСН|IIN|BIN)(?:/(?:ИИН|БИН|БСН|ЖСН))?[^\d\n]{0,12}(\d[\d  ]{8,18}\d)")
_NUMERIC_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})(?![\d.]?\d)")
_VAT = re.compile(r"(?:НДС|ҚҚС)(?:\s*12\s*%)?\s*[:—–-]?\s*(" + _AMOUNT + ")", re.IGNORECASE)
# "сверх"/"кроме того" count only right next to VAT: "НДС начисляется сверх цены", "Кроме того, НДС".
# On their own ("расходы сверх цены не возмещаются") they would hide a wrong VAT amount.
_VAT_EXCLUDED_HINT = re.compile(
    r"без\s+(?:уч[её]та\s+)?НДС|ҚҚС-?сыз|ҚҚС\s+есебінсіз"
    r"|(?:НДС|ҚҚС)\s+(?:\w+\s+){0,2}сверх|сверх\s+(?:\w+\s+){0,2}(?:НДС|ҚҚС)|кроме\s+того,?\s*(?:НДС|ҚҚС)",
    re.IGNORECASE,
)
_TOTAL_HINT = re.compile(r"итого|всего|барлығы|составляет|құрайды|цена|стоимость|сумма|сомасы", re.IGNORECASE)
_PER_DAY = re.compile(r"кажд\w* день|за день|әрбір\s+(?:\w+\s+){0,2}күн", re.IGNORECASE)
_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|процент\w*|пайыз\w*)", re.IGNORECASE)
_CAP = re.compile(
    r"не более|не\s+свыше|не\s+выше|не может превышать|не\s+долж(?:на|ен|но|ны)\s+превышать"
    r"|не\s+превыша\w*|ограничивается|максимум|в\s+пределах"
    r"|аспайтын|аспайды|аспауы|аспауға|артық емес|көп\s+емес|шектеледі",
    re.IGNORECASE,
)
_DEADLINE_CUE = re.compile(
    r"(?:не\s+позднее|в\s+срок\s+до|"
    r"(?:постав\w*|оплат\w*|исполн\w*|выполн\w*|оказа\w*|отгруз\w*|переда\w*|срок\w*)(?:\s+\w+){0,3}\s+до\b|"
    r"кешіктірмей|дейін)",
    re.IGNORECASE,
)
_TABLE_TOTAL_ROW = re.compile(r"\b(?:итого|всего|барлығы|total)\b", re.IGNORECASE)
_TABLE_HEADER_CELL = re.compile(
    r"(?:наименование|услуга|товар|описание|этап|позиция|атауы|қызмет|тауар|сипаттама|item|description|№|п/п)",
    re.IGNORECASE,
)
_TABLE_SUBTOTAL_OR_VAT = re.compile(
    r"(?:в\s+т\.?\s*ч\.?|в\s+том\s+числе|соның\s+ішінде|\bндс\b|\bққс\b|\bитого\b|\bвсего\b|\bбарлығы\b|\btotal\b"
    r"|скидк\w*|жеңілдік\w*|discount|аванс\w*|предоплат\w*)",
    re.IGNORECASE,
)
_CLAUSE_KEYWORDS = (
    r"п\.п\.|пп?\.|пункт\w*|подпункт\w*|тарма\w*|т\.|ст\.ст\.|ст\.|стать\w*|бап\w*"
    r"|раздел\w*|разд\.|гл\.|абз\.|ч\.|бөлім\w*|№"
    r"|окэд|кпвэд|тн\s*вэд|код\w*|гост(?:\s+р)?|снип|санпин|ст\s+рк|ту|исо|iso"
    r"|верси\w*|ред\.|редакц\w*|прил\.|приложени\w*|табл\.|рис\."
    r"|поз\.|стр\.|арт\.|субсч[её]т\w*|сч[её]т\w*|кбк"
)
_CLAUSE_PREFIX = re.compile(rf"(?:^|[^\wа-яёәіңғүұқөһ])(?:{_CLAUSE_KEYWORDS})\s*$", re.IGNORECASE)
_CHAINED_CLAUSE_PREFIX = re.compile(
    rf"(?:^|[^\wа-яёәіңғүұқөһ])(?:{_CLAUSE_KEYWORDS})\s*(?:\d{{1,2}}\.\d{{1,2}}\.\d{{2,4}}(?:\s*[,;\-–—]\s*|\s+(?:и|или|және|немесе)\s+))+$",
    re.IGNORECASE,
)
_CAP_PERCENT_BEFORE = re.compile(
    r"(?:не\s+более|не\s+свыше|не\s+выше|не\s+может\s+превышать|не\s+долж(?:на|ен|но|ны)\s+превышать"
    r"|не\s+превышающ\w*|ограничивается|максимум|в\s+пределах)\s*$",
    re.IGNORECASE,
)
_CAP_PERCENT_AFTER = re.compile(
    r"^\s*(?:-[дн]ан|-[дн]ен)?\s*(?:мөлшерінен\s+)?(?:аспайтын|аспайды|аспауы|аспауға|артық\s+емес|көп\s+емес)",
    re.IGNORECASE,
)
_RELATIVE_DURATION_RU = re.compile(
    r"^(?:не\s+позднее|в\s+срок\s+до|.{0,30}?\bдо)\s+"
    r"(?:\d{1,3}\s*(?:\([^)]+\)\s*)?(?:календарн\w*|рабоч\w*|банковск\w*)?\s*(?:дн\w*|дней|день|недел\w*|месяц\w*|лет|год\w*))",
    re.IGNORECASE,
)
_RELATIVE_DURATION_KK = re.compile(r"(?:күн\s+ішінде|жұмыс\s+күні|күнтізбелік\s+күн)\s*$", re.IGNORECASE)
_PAST_PARTICIPLE_RU = re.compile(
    r"^(?:поставл|оплач|исполн|выполн|оказа|отгруж|переда)\w*нн(?:ый|ая|ое|ые|ого|ой|ому|ым|ых|ую)\b",
    re.IGNORECASE,
)
_PAST_PARTICIPLE_KK = re.compile(
    r"^\s*(?:көрсетілген|орындалған|жеткізілген|атқарылған|берілген|төленген|жасалған)\b",
    re.IGNORECASE,
)
_BANK_CONTEXT = re.compile(r"(?:ИИК|IBAN|ЖСК|БИК|БСК|банк\w*|к/с|корр\.?\s*счет)\s*[^\n]{0,40}$|\bв\s+$", re.IGNORECASE)
_PARTY_NAME = re.compile(
    r'(?:(?:ТОО|АО|ЖШС|АҚ|ГКП|РГП|КГП|ИП|ЖК|КХ|ШҚ|LLP|JSC)\s*[«"„]([^»"”\n]{2,60})[»"”]'
    r'|[«"„]([^»"”\n]{2,60})[»"”]\s*(?:ЖШС|АҚ|ТОО|АО|ИП|ЖК|КХ|ШҚ))'
)
_OTHER_PARTY_CUE = re.compile(
    r"(?:\b(?:ИП|ЖК|КХ|ШҚ)\s+[А-ЯЁӘІҢҒҮҰҚӨҺ]"
    r"|(?:\n|^)\s*(?:Покупатель|Заказчик|Подрядчик|Исполнитель|Арендатор|Поставщик|Продавец|Арендодатель|Займодавец|Кредитор|Должник|Принципал|Агент|Комитент|Комиссионер"
    r"|Тапсырыс беруші|Сатып алушы|Мердігер|Орындаушы|Жеткізуші|Сатушы|Жалға беруші|Қарыз беруші"
    r"|Грузоотправитель|Грузополучатель|Плательщик|Гарант|Поручитель|Получатель|Алушы|Жіберуші|Төлеуші"
    r"|Директор|Генеральный директор|Руководитель|Представитель|Подписант|Басшы|Басшысы|Директоры|Өкіл|Өкілі"
    r"|Главный бухгалтер|Гл\.?\s*бухгалтер|Бухгалтер|Бас бухгалтер|Есепші|Контактное лицо|Байланыс тұлғасы)\s*:"
    r"|\bв\s+лице\b"
    r"|\b(?:директор\w*|руководител\w*|басшы\w*|өкіл\w*"
    r"|Покупатель|Заказчик|Подрядчик|Исполнитель|Арендатор|Поставщик|Продавец|Арендодатель"
    r"|Тапсырыс беруші|Сатып алушы|Мердігер|Орындаушы|Жеткізуші|Сатушы)\s+(?:[—–-]\s*)?[А-ЯЁӘІҢҒҮҰҚӨҺ][а-яёәіңғүұқөһ]+)"
)

SECTIONS = {
    "payment": re.compile(r"оплат|расч[её]т|төлем|payment", re.IGNORECASE),
    "liability": re.compile(r"ответственност|неустойк|пен[яиюей]\b|штраф|жауапкершілі|өсімпұл|айыппұл|тұрақсыздық|liabilit|penalt",
                            re.IGNORECASE),
    "disputes": re.compile(r"спор|разноглас|подсудн|арбитраж|дау\w*|талап-арыз|dispute|arbitration", re.IGNORECASE),
    "force_majeure": re.compile(r"непреодолим|форс-мажор|еңсерілмейтін|force majeure", re.IGNORECASE),
    "term": re.compile(r"вступает в силу|срок действия|действует до|күшіне ен|қолданыл\w*|effective|term of", re.IGNORECASE),
    "requisites": re.compile(r"реквизит|деректеме|\bИИК\b|\bБИК\b|\bЖСК\b|\bБСК\b|IBAN|\bKZ\d{2}|bank details", re.IGNORECASE),
}
REVIEW_CHECKS = ["amount_words", "identifiers", "dates", "vat", "penalties", "deadlines", "tables", "party_identifiers"]
HIGH_DAILY_PENALTY = Decimal("0.5")  # % per day, i.e. over 180% a year


@dataclass
class Finding:
    code: str
    severity: str
    quote: str
    page: int | None = None
    params: dict = field(default_factory=dict)


def _context(text: str, start: int, end: int, before: int = 40, after: int = 20) -> str:
    left = text.rfind("\n", 0, start)
    left = max(left + 1, start - before)
    right = text.find("\n", end)
    right = min(right if right != -1 else len(text), end + after)
    return " ".join(text[left:right].split())


def _amount(raw: str) -> Decimal | None:
    numbers = digit_numbers(raw)
    return numbers[0] if numbers else None


def document_kind(text: str) -> str:
    """contract | addendum | other (acts, invoices: section checks make no sense there)."""
    head = text[:400]
    if NOT_A_CONTRACT.search(head.split("\n", 1)[0]) or not CONTRACT_TITLE.search(head):
        return "other"
    return "addendum" if ADDENDUM_TITLE.search(head) else "contract"


_FRACTION_UNIT = re.compile(r"(?:/100\b|тиын\w*|тійін\w*|тн\.?|коп\w*|цент\w*|евроцент\w*)", re.IGNORECASE)
_CURRENCY_UNIT = re.compile(r"(?:тенге|теңге|тг\.?|kzt|руб\w*|rub|rur|доллар\w*(?:\s+США)?|евро|usd|eur)", re.IGNORECASE)
_BILLING_PERIOD_RU = re.compile(r"\bза\s+(?:\w+\s+){0,2}период\b", re.IGNORECASE)
_BILLING_PERIOD_KK = re.compile(r"^гі\s+(?:(?:есепті\s+)?кезең|мерзім)\b", re.IGNORECASE)


def check_amount_words(text: str, page: int | None) -> list[Finding]:
    findings = []
    for match in _DIGITS_WITH_WORDS.finditer(text):
        digits = _amount(match.group(1))
        words = words_to_numbers(match.group(2))
        if digits is None or len(words) != 1:
            continue  # nothing in words, or an OCR-broken word split the number
        if digits.normalize() != words[0].normalize():
            frac = digits - int(digits)
            if frac > 0 and Decimal(int(digits)) == words[0].normalize():
                cents = int((frac * 100).to_integral_value())
                inside = match.group(2)
                tail = text[match.end() : match.end() + 60]
                has_currency_inside = bool(re.search(rf"{_CURRENCY_UNIT.pattern}\s*$", inside, re.IGNORECASE))
                if (
                    re.search(rf"{_CURRENCY_UNIT.pattern}[,\s]+0?{cents}\s*{_FRACTION_UNIT.pattern}", tail, re.IGNORECASE)
                    or (has_currency_inside and re.match(rf"^[,\s]*0?{cents}\s*{_FRACTION_UNIT.pattern}", tail, re.IGNORECASE))
                ):
                    continue
                frac_match = _FRACTION_UNIT.search(tail)
                if frac_match and (has_currency_inside or _CURRENCY_UNIT.search(tail[: frac_match.start()])):
                    tail_words = words_to_numbers(tail[: frac_match.start()])
                    if len(tail_words) == 1 and tail_words[0] == Decimal(cents):
                        continue
            findings.append(Finding(
                "amount_words_mismatch", "high", _context(text, match.start(), match.end()), page,
                {"digits": f"{digits.normalize():f}", "words": f"{words[0].normalize():f}"},
            ))
    return findings


def check_identifiers(text: str, page: int | None) -> list[Finding]:
    findings = []
    for match in _IDENTIFIER.finditer(text):
        number = re.sub(r"\D", "", match.group(2))
        if len(number) == 12 and classify(number):
            continue
        reason = "checksum" if len(number) == 12 else "length"
        findings.append(Finding("invalid_identifier", "high", _context(text, match.start(), match.end()), page,
                                {"label": match.group(1), "number": number, "reason": reason}))
    return findings


def check_dates(text: str, page: int | None) -> list[Finding]:
    findings = []
    for match in _NUMERIC_DATE.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        # dd.mm.yyyy with a real-looking year is a date even after "по счету", "п." etc.
        full_year = len(match.group(3)) == 4 and 1990 <= int(match.group(3)) <= 2100
        if not full_year and _CLAUSE_PREFIX.search(text[max(0, match.start() - 20) : match.start()]) or _CHAINED_CLAUSE_PREFIX.search(
            text[max(line_start, match.start() - 80) : match.start()]
        ):
            continue
        if (
            len(match.group(3)) == 2
            and not text[line_start : match.start()].strip()
            and (
                re.match(r"\.\s", text[match.end() : match.end() + 2])
                or re.match(r"\s+(?!(?:г\.|года\b|ж\.|жыл\w*\b))[^\d\s—–-]",text[match.end() : match.end() + 12], re.IGNORECASE)
            )
        ):
            continue
        day, month, year = (int(part) for part in match.groups())
        short_year = year < 100
        try:
            date(year + 2000 if short_year else year, month, day)
        except ValueError:
            findings.append(Finding("invalid_date", "high", _context(text, match.start(), match.end()), page,
                                    {"date": match.group(0)}))
            continue
        if short_year:
            findings.append(Finding("two_digit_year", "low", _context(text, match.start(), match.end()), page,
                                    {"date": match.group(0)}))
    return findings


def check_vat(text: str, page: int | None) -> list[Finding]:
    findings = []
    for match in _VAT.finditer(text):
        if re.match(
            r"\s*(?:%|пайыз\w*|процент\w*|(?:\s*[-–—]\s*\d{4})?\s*(?:гг?\.|года?\b|жж?\.|жыл\w*\b))",
            text[match.end() : match.end() + 20],
            re.IGNORECASE,
        ):
            continue
        vat = _amount(match.group(1))
        if vat is None or vat < 100:
            continue  # "12" of "12%" or a rate, not an amount
        window = text[max(0, match.start() - 600): match.start()]
        candidates = []
        for line in window.split("\n"):
            if _TOTAL_HINT.search(line):
                candidates += [n for n in digit_numbers(line) if n > vat * 5]
        if not candidates:
            continue
        vat_excluded = bool(_VAT_EXCLUDED_HINT.search(window + match.group(0)))
        tol = max(Decimal("1"), vat * Decimal("0.005"))
        if any(
            abs(total * 12 / 112 - vat) <= tol
            or (vat_excluded and abs(total * Decimal("0.12") - vat) <= tol)
            for total in candidates
        ):
            continue
        total = max(candidates)
        findings.append(Finding("vat_mismatch", "medium", _context(text, match.start(), match.end(), 80), page, {
            "vat": f"{vat.normalize():f}", "total": f"{total.normalize():f}",
            "expected": f"{(total * 12 / 112).quantize(Decimal('0.01')):f}",
        }))
    return findings


_CAP_OBJECT = re.compile(
    r"\d|%|процент|пайыз|сумм|стоимост|цен[аыеу]|размер|обязательств|тенге|теңге|сома|құн",
    re.IGNORECASE,
)


def _penalty_cap(sentence: str) -> bool:
    """A cap counts only if it limits money or a share ("не более 10%"), not "не более 100 тонн"."""
    for cap in _CAP.finditer(sentence):
        after = sentence[cap.end() : cap.end() + 40]
        before = sentence[max(0, cap.start() - 40) : cap.start()]
        if re.match(r"\s*\d[\d\s.,]*\s*(?:тонн|кг|шт|ед|партий|м\b|км|л\b|дн|час|месяц|раз)", after, re.IGNORECASE):
            continue
        if _CAP_OBJECT.search(after):
            return True
        # kk puts the limit before the verb: "10%-дан аспайтын", "шарт сомасынан аспайды"
        if re.search(r"(?:%|пайыз|сома|құн)\S*\s+(?:мөлшерінен\s+)?$", before, re.IGNORECASE):
            return True
    return False


def check_penalties(text: str, page: int | None) -> list[Finding]:
    findings = []
    for sentence in re.split(r"\n|;", text):  # contract clauses are one line each
        per_day_match = _PER_DAY.search(sentence)
        if not per_day_match:
            continue
        percents = list(_PERCENT.finditer(sentence))
        if not percents:
            continue
        # Exclude cap percentages (e.g. "не более 10%", "10%-дан аспайтын") and pick the closest remaining rate.
        rate_candidates = [
            m for m in percents
            if not _CAP_PERCENT_BEFORE.search(sentence[max(0, m.start() - 30) : m.start()])
            and not _CAP_PERCENT_AFTER.match(sentence[m.end() : m.end() + 25])
        ] or percents
        percent = min(
            rate_candidates,
            key=lambda m: min(abs(m.end() - per_day_match.start()), abs(per_day_match.end() - m.start())),
        )
        rate = Decimal(percent.group(1).replace(",", "."))
        quote = " ".join(sentence.split())
        if rate > HIGH_DAILY_PENALTY:
            findings.append(Finding("high_daily_penalty", "medium", quote, page,
                                    {"rate": f"{rate.normalize():f}", "yearly": f"{(rate * 365).normalize():f}"}))
        elif not _penalty_cap(sentence):
            findings.append(Finding("uncapped_penalty", "low", quote, page, {"rate": f"{rate.normalize():f}"}))
    return findings


def check_sections(full_text: str) -> list[Finding]:
    return [Finding("missing_section", "medium" if name in {"liability", "payment"} else "low", "", None,
                    {"section": name})
            for name, pattern in SECTIONS.items() if not pattern.search(full_text)]


def check_deadlines_before_contract(ordered_chunks, full_text: str) -> list[Finding]:
    header_lines = [
        line for line in [ln.strip() for ln in full_text.splitlines() if ln.strip()][:8]
        if not _DEADLINE_CUE.search(line) and not re.search(r"действует\s+до", line, re.IGNORECASE)
    ]
    header_dates = dates_in("\n".join(header_lines))
    if not header_dates:
        return []
    contract_date = header_dates[0]
    findings = []
    for chunk in ordered_chunks:
        for sentence in re.split(r"\n|;", chunk.text):
            for match in _DEADLINE_CUE.finditer(sentence):
                cue = match.group(0).lower()
                if cue in {"дейін", "кешіктірмей"}:
                    tail_kk = sentence[match.end() : match.end() + 30]
                    if _PAST_PARTICIPLE_KK.match(tail_kk) or _BILLING_PERIOD_KK.match(tail_kk):
                        continue
                    before_cue = sentence[max(0, match.start() - 60) : match.start()].rsplit(",", 1)[-1]
                    if _RELATIVE_DURATION_KK.search(before_cue.strip()):
                        continue
                    found = dates_in(before_cue)[-1:]
                else:
                    if _PAST_PARTICIPLE_RU.match(match.group(0)):
                        continue
                    if _BILLING_PERIOD_RU.search(sentence[max(0, match.start() - 35) : match.end()]):
                        continue
                    snippet = sentence[match.start() : match.end() + 60].split(",", 1)[0]
                    if _RELATIVE_DURATION_RU.match(snippet):
                        continue
                    found = dates_in(snippet)[:1]
                earlier = [d for d in found if d < contract_date]
                if earlier:
                    findings.append(Finding(
                        "deadline_before_contract", "medium", " ".join(sentence.split()), chunk.page_number,
                        {"deadline": earlier[0].isoformat(), "contract_date": contract_date.isoformat()},
                    ))
                    break
    return findings


def check_table_totals(text: str, page: int | None) -> list[Finding]:
    findings = []
    lines = text.splitlines()
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 3:
            current.append(line)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)

    for block in blocks:
        rows: list[tuple[str, list[str]]] = []
        has_header_sep = False
        for raw in block:
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            if all(re.fullmatch(r"[-:\s]*", c) for c in cells):
                if len(rows) == 1:
                    has_header_sep = True
            else:
                rows.append((raw, cells))
        total_idx = next(
            (i for i, (_, cells) in enumerate(rows) if any(_TABLE_TOTAL_ROW.search(c) for c in cells[:-1])),
            None,
        )
        if total_idx is None or total_idx < 2:
            continue
        raw_total, total_cells = rows[total_idx]
        if _NUMERIC_DATE.search(total_cells[-1]) or "%" in total_cells[-1]:
            continue
        total_nums = digit_numbers(total_cells[-1])
        if len(total_nums) != 1:
            continue
        data_rows = rows[:total_idx]
        if (
            has_header_sep
            or not digit_numbers(data_rows[0][1][-1])
            or (
                any(_TABLE_HEADER_CELL.search(c) for c in data_rows[0][1][:-1])
                and re.search(r"[a-zа-яёәіңғүұқөһ]", data_rows[0][1][-1], re.IGNORECASE)
            )
        ):
            data_rows = data_rows[1:]
        if len(data_rows) < 2:
            continue
        values: list[Decimal] = []
        # Discount, VAT, advance rows may be added, subtracted or only informative ("в т.ч.").
        special: list[Decimal] = []
        valid = True
        for _, cells in data_rows:
            if len(cells) != len(total_cells):
                valid = False
                break
            if _NUMERIC_DATE.search(cells[-1]) or "%" in cells[-1]:
                valid = False
                break
            nums = digit_numbers(cells[-1])
            if len(nums) != 1:
                valid = False
                break
            negative = bool(re.match(r"^\s*[-−]\s*\d", cells[-1]))
            if negative or any(_TABLE_SUBTOTAL_OR_VAT.search(c) for c in cells[:-1]):
                special.append(abs(nums[0]))
            else:
                values.append(nums[0])
        if not valid or len(values) < 2 or len(special) > 3:
            continue
        row_sum = sum(values, Decimal("0"))
        total_val = total_nums[0]
        sums = {row_sum}
        for value in special:
            sums = {s + sign * value for s in sums for sign in (-1, 0, 1)}
        if all(abs(s - total_val) > Decimal("1") for s in sums):
            findings.append(Finding(
                "table_total_mismatch", "medium", " ".join(raw_total.split()), page,
                {"sum": f"{row_sum.normalize():f}", "total": f"{total_val.normalize():f}"},
            ))
    return findings


def check_party_identifier_conflict(ordered_chunks) -> list[Finding]:
    seen_parties: dict[str, str] = {}
    findings = []
    for chunk in ordered_chunks:
        matches = list(_PARTY_NAME.finditer(chunk.text))
        for idx, match in enumerate(matches):
            if _BANK_CONTEXT.search(chunk.text[max(0, match.start() - 45) : match.start()]):
                continue
            raw_inner = match.group(1) or match.group(2)
            norm = re.sub(r"\s+", " ", raw_inner.strip().lower())
            limit = matches[idx + 1].start() if idx + 1 < len(matches) else len(chunk.text)
            window = chunk.text[match.end() : min(limit, match.end() + 150)]
            cue_match = _OTHER_PARTY_CUE.search(window)
            if cue_match:
                window = window[: cue_match.start()]
            id_match = _IDENTIFIER.search(window)
            if not id_match:
                continue
            number = re.sub(r"\D", "", id_match.group(2))
            if len(number) != 12 or not classify(number):
                continue
            if norm in seen_parties:
                if seen_parties[norm] != number:
                    findings.append(Finding(
                        "party_identifier_conflict", "high",
                        _context(chunk.text, match.start(), match.end() + id_match.end()),
                        chunk.page_number,
                        {"party": " ".join(match.group(0).split()), "first": seen_parties[norm], "second": number},
                    ))
            else:
                seen_parties[norm] = number
    return findings


def review_chunks(chunks) -> dict:
    """`chunks` need `.text`, `.chunk_index`, `.page_number`. Returns {"kind": str, "findings": [Finding]}."""
    ordered = sorted(chunks, key=lambda chunk: chunk.chunk_index)
    full_text = "\n".join(chunk.text for chunk in ordered)
    findings: list[Finding] = []
    for chunk in ordered:
        for check in (check_amount_words, check_identifiers, check_dates, check_vat, check_penalties, check_table_totals):
            findings.extend(check(chunk.text, chunk.page_number))
    findings.extend(check_party_identifier_conflict(ordered))
    kind = document_kind(full_text)
    if kind == "contract":
        findings.extend(check_deadlines_before_contract(ordered, full_text))
        findings.extend(check_sections(full_text))
    unique, seen = [], set()
    for finding in findings:  # chunk overlap repeats the same text
        key = (finding.code, finding.quote, tuple(sorted(finding.params.items())))
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    unique.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.page or 0))
    return {"kind": kind, "findings": unique}
