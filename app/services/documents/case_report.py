"""Export a case overview (parties, timeline, contradictions, cross-doc review) as Markdown or HTML."""
from __future__ import annotations

from html import escape
import io

from app.schemas.case import CaseDetail, CaseReview


def _page_suffix(page: int | None) -> str:
    return f", стр. {page}" if page is not None else ""


def render_case_report_markdown(detail: CaseDetail, review: CaseReview) -> str:
    lines: list[str] = [
        f"# Отчёт по делу: {detail.name}",
        "",
        f"- **ID дела:** {detail.id}",
        f"- **Документы:** {', '.join(d.filename for d in detail.documents) or '—'}",
        "",
        "## Участники",
    ]
    if not detail.parties:
        lines.append("_Корректных ИИН/БИН не найдено._")
    else:
        for p in detail.parties:
            docs = ", ".join(f"{d.filename}{_page_suffix(d.page)}" for d in p.documents)
            lines.append(f"- **{p.kind} {p.number}** ({docs})")
            if p.context:
                lines.append(f"  > «{p.context}»")

    lines.extend(["", "## Сверка документов (без ИИ)"])
    if not review.findings:
        lines.append("_Расхождений не найдено._")
    else:
        for f in review.findings:
            lines.append(f"- **[{f.severity}] {f.code}** ({f.params})")
            lines.append(f"  - {f.primary_document_name}{_page_suffix(f.primary_page)}: «{f.primary_quote}»")
            lines.append(f"  - {f.secondary_document_name}{_page_suffix(f.secondary_page)}: «{f.secondary_quote}»")

    lines.extend(["", "## Противоречия (по извлечённым условиям)"])
    if not detail.contradictions:
        lines.append("_Противоречий не найдено._")
    else:
        for c in detail.contradictions:
            lines.append(f"- **{c.label}**")
            for v in c.values:
                val = f"{v.value} {v.unit}".strip()
                lines.append(f"  - **{val}** — {v.document_name}{_page_suffix(v.page)}: «{v.quote}»")

    lines.extend(["", "## Хронология"])
    if not detail.timeline:
        lines.append("_Подтверждённых дат нет._")
    else:
        for entry in detail.timeline:
            lines.append(
                f"- **{entry.date}** · {entry.label} — {entry.document_name}{_page_suffix(entry.page)}: «{entry.quote}»"
            )

    lines.append("")
    return "\n".join(lines)


def render_case_report_docx(detail: CaseDetail, review: CaseReview) -> bytes:
    """The same report as a Word file: lawyers edit and send reports in Word."""
    from docx import Document as WordDocument

    word = WordDocument()
    word.add_heading(f"Отчёт по делу: {detail.name}", level=0)
    word.add_paragraph(f"Документы: {', '.join(d.filename for d in detail.documents) or '—'}")

    def quote(text: str) -> None:
        paragraph = word.add_paragraph(f"«{text}»")
        paragraph.paragraph_format.left_indent = 360000  # ~1 cm in EMU
        paragraph.runs[0].italic = True

    word.add_heading("Участники", level=1)
    if not detail.parties:
        word.add_paragraph("Корректных ИИН/БИН не найдено.")
    for p in detail.parties:
        docs = ", ".join(f"{d.filename}{_page_suffix(d.page)}" for d in p.documents)
        word.add_paragraph(f"{p.kind} {p.number} ({docs})", style="List Bullet")
        if p.context:
            quote(p.context)

    word.add_heading("Сверка документов (без ИИ)", level=1)
    if not review.findings:
        word.add_paragraph("Расхождений не найдено.")
    for f in review.findings:
        params = ", ".join(f"{k}={v}" for k, v in f.params.items())
        word.add_paragraph(f"[{f.severity}] {f.code} ({params})", style="List Bullet")
        word.add_paragraph(f"{f.primary_document_name}{_page_suffix(f.primary_page)}:")
        quote(f.primary_quote)
        word.add_paragraph(f"{f.secondary_document_name}{_page_suffix(f.secondary_page)}:")
        quote(f.secondary_quote)

    word.add_heading("Противоречия (по извлечённым условиям)", level=1)
    if not detail.contradictions:
        word.add_paragraph("Противоречий не найдено.")
    for c in detail.contradictions:
        word.add_paragraph(c.label, style="List Bullet")
        for v in c.values:
            word.add_paragraph(f"{f'{v.value} {v.unit}'.strip()} — {v.document_name}{_page_suffix(v.page)}:")
            quote(v.quote)

    word.add_heading("Хронология", level=1)
    if not detail.timeline:
        word.add_paragraph("Подтверждённых дат нет.")
    for entry in detail.timeline:
        word.add_paragraph(
            f"{entry.date} · {entry.label} — {entry.document_name}{_page_suffix(entry.page)}", style="List Number"
        )
        quote(entry.quote)

    buffer = io.BytesIO()
    word.save(buffer)
    return buffer.getvalue()


def render_case_report_html(detail: CaseDetail, review: CaseReview) -> str:
    def e(val: object) -> str:
        return escape(str(val), quote=True)

    docs_html = ", ".join(e(d.filename) for d in detail.documents) or "—"

    if not detail.parties:
        parties_html = "<p><em>Корректных ИИН/БИН не найдено.</em></p>"
    else:
        items = []
        for p in detail.parties:
            docs = ", ".join(f"{e(d.filename)}{e(_page_suffix(d.page))}" for d in p.documents)
            ctx = f"<blockquote>«{e(p.context)}»</blockquote>" if p.context else ""
            items.append(f"<li><strong>{e(p.kind)} {e(p.number)}</strong> ({docs}){ctx}</li>")
        parties_html = f"<ul>{''.join(items)}</ul>"

    if not review.findings:
        review_html = "<p><em>Расхождений не найдено.</em></p>"
    else:
        items = []
        for f in review.findings:
            params = ", ".join(f"{e(k)}={e(v)}" for k, v in f.params.items())
            items.append(
                "<li>"
                f"<strong>[{e(f.severity)}] {e(f.code)}</strong> ({params})"
                "<ul>"
                f"<li>{e(f.primary_document_name)}{e(_page_suffix(f.primary_page))}: <blockquote>«{e(f.primary_quote)}»</blockquote></li>"
                f"<li>{e(f.secondary_document_name)}{e(_page_suffix(f.secondary_page))}: <blockquote>«{e(f.secondary_quote)}»</blockquote></li>"
                "</ul>"
                "</li>"
            )
        review_html = f"<ul>{''.join(items)}</ul>"

    if not detail.contradictions:
        contradictions_html = "<p><em>Противоречий не найдено.</em></p>"
    else:
        items = []
        for c in detail.contradictions:
            vals = "".join(
                f"<li><strong>{e(f'{v.value} {v.unit}'.strip())}</strong> — "
                f"{e(v.document_name)}{e(_page_suffix(v.page))}: <blockquote>«{e(v.quote)}»</blockquote></li>"
                for v in c.values
            )
            items.append(f"<li><strong>{e(c.label)}</strong><ul>{vals}</ul></li>")
        contradictions_html = f"<ul>{''.join(items)}</ul>"

    if not detail.timeline:
        timeline_html = "<p><em>Подтверждённых дат нет.</em></p>"
    else:
        items = [
            f"<li><strong>{e(entry.date)}</strong> · {e(entry.label)} — "
            f"{e(entry.document_name)}{e(_page_suffix(entry.page))}: <blockquote>«{e(entry.quote)}»</blockquote></li>"
            for entry in detail.timeline
        ]
        timeline_html = f"<ol>{''.join(items)}</ol>"

    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"ru\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        f"<title>Отчёт по делу: {e(detail.name)}</title>\n"
        "<style>"
        "body{font-family:system-ui,-apple-system,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;line-height:1.5;color:#1f2328;}"
        "blockquote{margin:4px 0 8px;padding-left:12px;border-left:3px solid #d0d7de;color:#57606a;}"
        "h1,h2{border-bottom:1px solid #d0d7de;padding-bottom:4px;}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"<h1>Отчёт по делу: {e(detail.name)}</h1>\n"
        f"<p><strong>ID дела:</strong> {e(detail.id)}<br><strong>Документы:</strong> {docs_html}</p>\n"
        "<h2>Участники</h2>\n"
        f"{parties_html}\n"
        "<h2>Сверка документов (без ИИ)</h2>\n"
        f"{review_html}\n"
        "<h2>Противоречия (по извлечённым условиям)</h2>\n"
        f"{contradictions_html}\n"
        "<h2>Хронология</h2>\n"
        f"{timeline_html}\n"
        "</body>\n"
        "</html>\n"
    )
