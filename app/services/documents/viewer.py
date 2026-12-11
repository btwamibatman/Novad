"""Page viewer support: page count, page text and quote location on the original PDF.

Quotes come from model answers, rule findings and case facts. They are usually close to the
text layer but not identical (collapsed whitespace, quotes, ellipses), so the search falls back
to overlapping word windows. Scanned pages without a text layer give no rectangles; the viewer
then highlights the quote in the extracted page text instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

_STRIP = "«»\"'“”„…. \n\t"
_WINDOW_WORDS = 6
_MAX_RECTS = 40


class ViewerError(Exception):
    pass


@dataclass
class QuoteLocation:
    page: int | None
    rects: list[list[float]] = field(default_factory=list)
    matched: bool = False


def normalize_quote(quote: str) -> str:
    text = quote.replace("…", " ").replace("...", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip(_STRIP)


def page_count(path: Path) -> int:
    try:
        with pymupdf.open(path) as document:
            return document.page_count
    except Exception as error:  # corrupt or unreadable file
        raise ViewerError("Unable to open PDF") from error


def _search_page(page: pymupdf.Page, quote: str) -> list[pymupdf.Rect]:
    hits = page.search_for(quote)
    if hits:
        return hits
    words = quote.split(" ")
    if len(words) <= _WINDOW_WORDS:
        # Short quote with no exact hit: try its longest words alone would be too noisy.
        return []
    found: list[pymupdf.Rect] = []
    step = max(_WINDOW_WORDS // 2, 1)
    for start in range(0, len(words) - _WINDOW_WORDS + 1, step):
        window = " ".join(words[start : start + _WINDOW_WORDS])
        for rect in page.search_for(window):
            if not any(rect == existing for existing in found):
                found.append(rect)
        if len(found) >= _MAX_RECTS:
            break
    return found


def _normalized(rects: list[pymupdf.Rect], page: pymupdf.Page) -> list[list[float]]:
    width, height = page.rect.width or 1, page.rect.height or 1
    return [
        [round(r.x0 / width, 4), round(r.y0 / height, 4), round(r.x1 / width, 4), round(r.y1 / height, 4)]
        for r in rects[:_MAX_RECTS]
    ]


def locate_quote(path: Path, quote: str, page: int | None = None) -> QuoteLocation:
    """Find the quote on the given page, or on any page when the page is unknown or wrong."""
    text = normalize_quote(quote)
    if not text:
        return QuoteLocation(page=page)
    try:
        with pymupdf.open(path) as document:
            order = list(range(1, document.page_count + 1))
            if page is not None and 1 <= page <= document.page_count:
                order.remove(page)
                order.insert(0, page)
            for number in order:
                pdf_page = document.load_page(number - 1)
                rects = _search_page(pdf_page, text)
                if rects:
                    return QuoteLocation(page=number, rects=_normalized(rects, pdf_page), matched=True)
    except Exception as error:
        raise ViewerError("Unable to search PDF") from error
    return QuoteLocation(page=page if page is not None else None)
