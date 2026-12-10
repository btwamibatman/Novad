"""Deadlines as an iCalendar (RFC 5545) file: one all-day event per confirmed deadline."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.schemas.case import CaseDeadline


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "")
    )


def _fold(line: str) -> list[str]:
    """Lines longer than 75 octets are folded with CRLF + space (RFC 5545 3.1)."""
    out, current = [], ""
    for char in line:
        if len((current + char).encode("utf-8")) > 75:
            out.append(current)
            current = " " + char
        else:
            current += char
    out.append(current)
    return out


def render_deadlines_ics(deadlines: list[CaseDeadline], now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Novad//Case deadlines//RU",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Novad — сроки по делам",
    ]
    for item in deadlines:
        day = date.fromisoformat(item.date)
        page = f", стр. {item.page}" if item.page else ""
        lines += [
            "BEGIN:VEVENT",
            f"UID:novad-{item.case_id}-{item.document_id}-{item.key}-{day:%Y%m%d}@novad.local",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(f'{item.label}: {item.case_name}')}",
            f"DESCRIPTION:{_escape(f'{item.document_name}{page}: «{item.quote}»')}",
            # reminder three days before
            "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escape(item.label)}", "TRIGGER:-P3D", "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"
