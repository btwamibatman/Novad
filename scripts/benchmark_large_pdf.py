"""How long and how much memory a big case file takes to analyse.

    python scripts/benchmark_large_pdf.py --text-pages 300 --scan-pages 20

Builds a synthetic ru/kk contract-like PDF (text pages + image-only "scanned" pages),
runs the same extraction + chunking as the worker and prints time per stage, pages per
second, peak memory and the number of chunks (each ~6500 chars of chunks is one AI call
during case term extraction). Use the numbers to choose MAX_PDF_PAGES and timeouts.
Run it where Tesseract is installed (the Docker image) for the scanned pages.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf  # noqa: E402

PARAGRAPH = (
    "{n}. Поставщик обязуется передать Покупателю товар в срок до 15.03.2026 г. "
    "Цена договора составляет 1 250 000 (один миллион двести пятьдесят тысяч) тенге, "
    "в том числе НДС 12%. За каждый день просрочки начисляется пеня 0,1%, но не более 10% "
    "от суммы договора. Жеткізуші тауарды 2026 жылғы 15 наурызға дейін береді. "
)
FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",  # Docker image
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]


def _font() -> str:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    raise SystemExit("No Cyrillic TTF font found; add one to FONT_CANDIDATES")


def build_pdf(path: Path, text_pages: int, scan_pages: int) -> None:
    font = _font()
    pdf = pymupdf.open()
    for number in range(text_pages + scan_pages):
        page = pdf.new_page()
        body = "".join(PARAGRAPH.format(n=f"{number + 1}.{i + 1}") for i in range(6))
        page.insert_textbox(pymupdf.Rect(50, 50, 545, 790), body, fontsize=10, fontname="body", fontfile=font)
        if number >= text_pages:  # replace by a picture of itself: no text layer, needs OCR
            picture = page.get_pixmap(dpi=200)
            pdf.delete_page(number)
            scanned = pdf.new_page(pno=number)
            scanned.insert_image(scanned.rect, pixmap=picture)
    pdf.save(path, garbage=3, deflate=True)
    pdf.close()


class PeakMemory:
    """Peak resident memory of this process (OCR runs Tesseract in child processes)."""

    def __init__(self) -> None:
        self.peak = 0
        self._stop = threading.Event()

    def _rss(self) -> int:
        try:
            import psutil

            return psutil.Process().memory_info().rss
        except ImportError:
            try:
                with open("/proc/self/statm") as statm:
                    import os

                    return int(statm.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
            except OSError:
                return 0

    def __enter__(self):
        def watch():
            while not self._stop.is_set():
                self.peak = max(self.peak, self._rss())
                time.sleep(0.2)

        self._thread = threading.Thread(target=watch, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--text-pages", type=int, default=300)
    parser.add_argument("--scan-pages", type=int, default=0)
    args = parser.parse_args()

    from app.services.documents.chunks import build_document_chunks
    from app.services.text_analysis import extract_pdf_pages_with_ocr

    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "big-case.pdf"
        started = time.perf_counter()
        build_pdf(path, args.text_pages, args.scan_pages)
        total = args.text_pages + args.scan_pages
        print(f"built {total} pages ({args.scan_pages} scanned), {path.stat().st_size / 1e6:.1f} MB "
              f"in {time.perf_counter() - started:.1f}s")

        with PeakMemory() as memory:
            started = time.perf_counter()
            pages = extract_pdf_pages_with_ocr(path)
            extract_s = time.perf_counter() - started
            started = time.perf_counter()
            chunks = build_document_chunks(pages)
            chunk_s = time.perf_counter() - started

        chars = sum(len(chunk.text) for chunk in chunks)
        print(f"extract+OCR: {extract_s:.1f}s ({total / max(extract_s, 1e-9):.1f} pages/s)")
        print(f"chunking:    {chunk_s:.1f}s, {len(chunks)} chunks, {chars / 1e6:.2f} M chars")
        print(f"AI calls for case term extraction: ~{max(1, round(chars / 6500))}")
        if memory.peak:
            print(f"peak memory: {memory.peak / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
