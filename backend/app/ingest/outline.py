from __future__ import annotations

import re
import json
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf

from app.ingest.parser import ParsedBook, _is_page_token, parse_pdf

MIN_REPEATS = 5   # a header line must repeat on this many pages to count as a heading


@dataclass
class OutlineEntry:
    level: int
    title: str
    pdf_page: int


@dataclass
class Outline:
    source: str                      # "bookmarks", "headers" or "none"
    entries: list[OutlineEntry]


JUNK = re.compile(r"(\.pdf$|^blank page$)", re.IGNORECASE)


def _from_bookmarks(path: Path) -> list[OutlineEntry]:
    entries = []
    for level, title, page in pymupdf.open(path).get_toc():
        title = " ".join(str(title).split()).rstrip("*").strip()
        if title and page >= 1 and not JUNK.search(title):
            entries.append(OutlineEntry(level, title, page))
    entries.sort(key=lambda e: e.pdf_page)      # out-of-order bookmarks can't reset the chain
    return entries


def _running_header(text: str) -> str | None:
    for ln in [x.strip() for x in text.splitlines() if x.strip()][:3]:
        if not _is_page_token(ln) and 3 <= len(ln) < 80:
            return ln
    return None


def _from_headers(book: ParsedBook) -> list[OutlineEntry]:
    headers = {p.pdf_page: _running_header(p.text) for p in book.pages}
    counts = Counter(h for h in headers.values() if h)
    entries, last = [], None
    for page in book.pages:
        h = headers[page.pdf_page]
        if h and counts[h] >= MIN_REPEATS and h != last:
            entries.append(OutlineEntry(1, h, page.pdf_page))
            last = h
    return entries


def build_outline(path: str | Path, book: ParsedBook) -> Outline:
    entries = _from_bookmarks(Path(path))
    if entries:
        return Outline("bookmarks", entries)
    entries = _from_headers(book)
    return Outline("headers" if entries else "none", entries)


def headings_for_page(outline: Outline, pdf_page: int) -> list[str]:
    """The chain of headings in effect on a page, e.g. ['Chapter 7', '7.2 Electric Potential Energy']."""
    stack: list[OutlineEntry] = []
    for e in outline.entries:
        if e.pdf_page > pdf_page:
            continue
        stack = [s for s in stack if s.level < e.level]
        stack.append(e)
    return [s.title for s in stack]


def save_outline(outline: Outline, index_dir: Path) -> None:
    data = {"source": outline.source, "entries": [asdict(e) for e in outline.entries]}
    (index_dir / "outline.json").write_text(
        json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8"
    )


def load_outline(index_dir: Path) -> Outline | None:
    f = index_dir / "outline.json"
    if not f.exists():
        return None
    data = json.loads(f.read_text(encoding="utf-8"))
    return Outline(data["source"], [OutlineEntry(**e) for e in data["entries"]])


if __name__ == "__main__":
    # python -m app.ingest.outline <pdf> <index_dir> [pdf_page ...]
    pdf, index_dir = Path(sys.argv[1]), Path(sys.argv[2])
    outline = build_outline(pdf, parse_pdf(pdf))
    save_outline(outline, index_dir)
    print(f"source={outline.source} entries={len(outline.entries)}")
    for e in outline.entries[:8]:
        print(f"  {'  ' * (e.level - 1)}{e.title}  (pdf {e.pdf_page})")
    for n in sys.argv[3:]:
        print(f"pdf page {n}: {' > '.join(headings_for_page(outline, int(n))) or '(none)'}")