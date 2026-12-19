from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pymupdf  

from app.core.errors import NoTextLayerError, PdfParseError, PdfPasswordError

ROMAN = re.compile(
    r"^(?=[ivxlcdm]+$)m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$",
    re.IGNORECASE,
)
MARGIN = 0.10  # top/bottom 10% of the page is treated as header/footer


@dataclass
class PageText:
    pdf_page: int                 # 1-based position in the PDF file
    printed_page: str | None      # "xii", "57", or None if not found
    printed_source: str | None    # "label", "margin" or None (for debugging)
    text: str

    @property
    def has_text(self) -> bool:
        return len(self.text.strip()) > 20


@dataclass
class ParsedBook:
    file_hash: str
    title: str | None
    page_count: int
    pages: list[PageText]


def file_hash(path: Path) -> str:
    """SHA-256 of the file contents, used to detect duplicate uploads."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_page_token(s: str) -> bool:
    s = s.strip()
    return bool(s) and ((s.isdigit() and len(s) <= 4) or bool(ROMAN.match(s)))


def _printed_from_margins(page: pymupdf.Page) -> str | None:
    height = page.rect.height
    for block in page.get_text("blocks"):
        _, y0, _, y1, text = block[:5]
        in_margin = y1 < height * MARGIN or y0 > height * (1 - MARGIN)
        if not in_margin:
            continue
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        # header/footer may read "290 / Chapter 7 | ..." or "Chapter 7 | ... / 291"
        for candidate in (lines[0], lines[-1]):
            if _is_page_token(candidate):
                return candidate
    return None


def _printed_page(page: pymupdf.Page) -> tuple[str | None, str | None]:
    label = page.get_label()  # printed label if the PDF defines page labels
    if label:
        return label, "label"
    guess = _printed_from_margins(page)
    return (guess, "margin") if guess else (None, None)


def parse_pdf(path: str | Path) -> ParsedBook:
    path = Path(path)
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise PdfParseError(f"Could not open {path.name}: {e}") from e

    if doc.needs_pass:
        raise PdfPasswordError(f"{path.name} is password protected.")

    pages: list[PageText] = []
    for i, page in enumerate(doc):
        printed, source = _printed_page(page)
        pages.append(
            PageText(
                pdf_page=i + 1,
                printed_page=printed,
                printed_source=source,
                text=page.get_text("text"),
            )
        )

    with_text = sum(p.has_text for p in pages)
    if with_text < max(1, int(0.1 * len(pages))):
        raise NoTextLayerError(
            "No readable text found, even after OCR. Try a clearer scan of the book."
        )

    return ParsedBook(
        file_hash=file_hash(path),
        title=(doc.metadata or {}).get("title") or None,
        page_count=len(pages),
        pages=pages,
    )


if __name__ == "__main__":
    # usage: python -m app.ingest.parser <pdf> [first_pdf_page] [last_pdf_page]
    book = parse_pdf(sys.argv[1])
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    last = int(sys.argv[3]) if len(sys.argv) > 3 else min(first + 9, book.page_count)

    print(f"title={book.title!r} pages={book.page_count} hash={book.file_hash[:12]}")
    for p in book.pages[first - 1 : last]:
        preview = " ".join(p.text.split())[:70]
        print(f"pdf={p.pdf_page:<4} printed={str(p.printed_page):<6} "
              f"via={str(p.printed_source):<7} | {preview}")