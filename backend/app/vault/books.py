from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.core.ids import book_id_from_hash, slugify


def books_root() -> Path:
    root = settings.vault_dir / "books"
    root.mkdir(parents=True, exist_ok=True)
    return root


def read_meta(book_dir: Path) -> dict:
    return json.loads((book_dir / "book.json").read_text(encoding="utf-8"))


def write_meta(book_dir: Path, meta: dict) -> None:
    tmp = book_dir / "book.json.tmp"
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(book_dir / "book.json")          # atomic: a crash never leaves half a file


def _book_dirs() -> list[Path]:
    return [d for d in sorted(books_root().iterdir()) if (d / "book.json").exists()]


SHELVES = ("reading", "completed")


def with_shelf(meta: dict) -> dict:
    """Books made before shelves existed count as "reading"."""
    shelf = meta.get("shelf")
    return {**meta, "shelf": shelf if shelf in SHELVES else "reading"}


def set_shelf(book_dir: Path, shelf: str) -> dict:
    """Move a book between the reading shelf and the completed shelf.
    Only a label changes: the PDF, notes and index are never touched."""
    if shelf not in SHELVES:
        raise ValueError(f"shelf must be one of {SHELVES}")
    meta = read_meta(book_dir)
    meta["shelf"] = shelf
    meta["shelf_changed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_meta(book_dir, meta)
    return with_shelf(meta)


def list_books() -> list[dict]:
    return [with_shelf(read_meta(d)) for d in _book_dirs()]


def find_book_dir(book_id: str) -> Path | None:
    # Lookup is by the ID inside book.json, so a renamed or moved folder still works.
    return next((d for d in _book_dirs() if read_meta(d).get("id") == book_id), None)


def find_by_hash(file_hash: str) -> Path | None:
    return next((d for d in _book_dirs() if read_meta(d).get("file_hash") == file_hash), None)


def create_book(src_pdf: Path, file_hash: str, title: str) -> Path:
    book_id = book_id_from_hash(file_hash)
    book_dir = books_root() / f"{slugify(title)}-{book_id}"
    book_dir.mkdir(parents=True)
    shutil.copy2(src_pdf, book_dir / "source.pdf")
    write_meta(
        book_dir,
        {
            "id": book_id,
            "title": title,
            "file_hash": file_hash,
            "status": "ingesting",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    )
    return book_dir