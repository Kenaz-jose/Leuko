"""Sentences the student highlights, saved per chapter as one readable Markdown file."""
from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path

from app.vault.chapters import add_to_hub, chapter_for
from app.vault.schema import fm_lines

_LOCK = threading.Lock()
_BLOCK = re.compile(
    r"### pdf (\d+) · printed (.*?) \^h-([0-9a-f]+)\n> (.*?)(?:\nWhy it matters: (.*))?\s*$", re.DOTALL
)


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _file(book_dir: Path, chapter: str) -> Path:
    return book_dir / "chapters" / chapter / "highlights" / f"{chapter}-highlights.md"


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    chunks = re.split(r"(?m)^(?=### pdf )", path.read_text(encoding="utf-8"))[1:]
    out = []
    for c in chunks:
        if m := _BLOCK.match(c.strip()):
            out.append({"pdf_page": int(m[1]), "printed_page": m[2], "id": m[3],
                        "quote": m[4].strip(), "note": (m[5] or "").strip()})
    return out


def _write(path: Path, chapter: str, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    extra = "\n".join(fm_lines("highlights", chapter))
    parts = [f"---\ntype: highlights\n{extra}\n---\n\n# Highlights\n"]
    for h in sorted(items, key=lambda h: h["pdf_page"]):
        block = f"\n### pdf {h['pdf_page']} · printed {h['printed_page'] or '?'} ^h-{h['id']}\n> {h['quote']}\n"
        if h["note"]:
            block += f"Why it matters: {h['note']}\n"
        parts.append(block)
    path.write_text("".join(parts), encoding="utf-8")


def add_highlight(book_dir: Path, pdf_page: int, printed_page: str, quote: str, note: str = "") -> dict:
    quote, note = _one_line(quote), _one_line(note)
    chapter = chapter_for(book_dir, pdf_page)
    key = f"{pdf_page}:{re.sub(r'[\W_]+', '', quote.lower())}"
    hid = hashlib.sha1(key.encode()).hexdigest()[:8]
    path = _file(book_dir, chapter)
    with _LOCK:
        items = _read(path)
        if not any(h["id"] == hid for h in items):        # the same sentence twice is one highlight
            items.append({"pdf_page": pdf_page, "printed_page": printed_page, "id": hid,
                          "quote": quote, "note": note})
            _write(path, chapter, items)
            add_to_hub(book_dir, path, "Highlights")
    return {"id": hid, "chapter": chapter, "pdf_page": pdf_page, "printed_page": printed_page,
            "quote": quote, "note": next(h["note"] for h in _read(path) if h["id"] == hid)}


def list_highlights(book_dir: Path) -> list[dict]:
    """Re-read from disk every time: the student may edit these files in Obsidian."""
    out = []
    for path in sorted(book_dir.glob("chapters/*/highlights/*-highlights.md")):
        chapter = path.parent.parent.name
        out += [{**h, "chapter": chapter} for h in _read(path)]
    return sorted(out, key=lambda h: (h["pdf_page"], h["id"]))


def _change(book_dir: Path, hid: str, note: str | None) -> bool:
    for path in book_dir.glob("chapters/*/highlights/*-highlights.md"):
        chapter = path.parent.parent.name
        with _LOCK:
            items = _read(path)
            hit = next((h for h in items if h["id"] == hid), None)
            if not hit:
                continue
            if note is None:
                items.remove(hit)
            else:
                hit["note"] = _one_line(note)
            _write(path, chapter, items)
            return True
    return False


def delete_highlight(book_dir: Path, hid: str) -> bool:
    return _change(book_dir, hid, None)


def set_note(book_dir: Path, hid: str, note: str) -> bool:
    return _change(book_dir, hid, note)
