from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException

from app.vault.books import find_book_dir, read_meta

from app.ingest.pipeline import ensure_index

def get_book_dir(book_id: str) -> Path:
    d = find_book_dir(book_id)
    if d is None:
        raise HTTPException(404, "Book not found.")
    return d


def get_ready_book_dir(book_id: str) -> Path:
    d = get_book_dir(book_id)
    status = read_meta(d).get("status")
    if status != "ready":
        raise HTTPException(409, f"This book is not ready yet (status: {status}).")
    if not ensure_index(d):
        raise HTTPException(409, "The search index was missing and is being rebuilt. Try again in a minute.")
    return d