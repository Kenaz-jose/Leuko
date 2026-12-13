from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from app.ingest.parser import ParsedBook, _is_page_token

MAX_CHARS = 1200
MIN_REPEATS = 5        # an edge line seen on this many pages is header/footer boilerplate
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Chunk:
    chunk_id: str
    pdf_page: int
    printed_page: str | None
    text: str


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _find_boilerplate(book: ParsedBook) -> set[str]:
    """Lines that keep showing up at the top or bottom of pages (running headers, footers)."""
    counts: Counter[str] = Counter()
    for page in book.pages:
        lines = _lines(page.text)
        for ln in set(lines[:2] + lines[-2:]):
            if len(ln) < 120:
                counts[ln] += 1
    return {ln for ln, n in counts.items() if n >= MIN_REPEATS}


def _clean_page(text: str, boilerplate: set[str]) -> str:
    lines = _lines(text)
    # drop only at the edges, so a body line that matches is never lost
    while lines and (lines[0] in boilerplate or _is_page_token(lines[0])):
        lines.pop(0)
    while lines and (lines[-1] in boilerplate or _is_page_token(lines[-1])):
        lines.pop()
    return " ".join(lines)


def _pack(sentences: list[str], max_chars: int) -> list[str]:
    chunks, current = [], ""
    for s in sentences:
        if current and len(current) + len(s) + 1 > max_chars:
            chunks.append(current)
            current = s                      # no overlap yet, keep it simple
        else:
            current = f"{current} {s}".strip()
    if current:
        chunks.append(current)
    return chunks


def chunk_book(book: ParsedBook, max_chars: int = MAX_CHARS) -> list[Chunk]:
    boilerplate = _find_boilerplate(book)
    chunks: list[Chunk] = []
    for page in book.pages:
        if not page.has_text:
            continue
        body = _clean_page(page.text, boilerplate)
        if not body:
            continue
        pieces = _pack(SENTENCE_SPLIT.split(body), max_chars)
        for i, piece in enumerate(pieces):
            chunks.append(
                Chunk(
                    chunk_id=f"{book.file_hash[:8]}-p{page.pdf_page:04d}-{i:02d}",
                    pdf_page=page.pdf_page,
                    printed_page=page.printed_page,
                    text=piece,
                )
            )
    return chunks


if __name__ == "__main__":
    import sys
    from app.ingest.parser import parse_pdf

    book = parse_pdf(sys.argv[1])
    chunks = chunk_book(book)
    print(f"{len(chunks)} chunks from {book.page_count} pages")
    page = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    for c in chunks:
        if c.pdf_page == page:
            print(f"\n[{c.chunk_id}] printed={c.printed_page} len={len(c.text)}\n{c.text}")