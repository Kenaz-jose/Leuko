from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pymupdf
from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Literal

from app.api.deps import get_book_dir
from app.core.errors import PdfParseError, PdfPasswordError
from app.ingest.parser import file_hash
from app.ingest.pipeline import PROGRESS, ingest_book
from app.vault.books import (create_book, find_by_hash, list_books, read_meta, set_shelf,
                             with_shelf, write_meta)

router = APIRouter(tags=["books"])


def _quick_title(path: Path, filename: str) -> str:
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise PdfParseError(f"Could not open {filename}: {e}") from e
    if doc.needs_pass:
        raise PdfPasswordError(f"{filename} is password protected.")
    return ((doc.metadata or {}).get("title") or "").strip() or Path(filename).stem


@router.get("/books")
def get_books():
    return list_books()


@router.get("/books/{book_id}")
def get_book(book_id: str):
    meta = read_meta(get_book_dir(book_id))
    return {**with_shelf(meta), "progress": PROGRESS.get(book_id)}


@router.get("/books/{book_id}/pdf")
def get_pdf(book_id: str):
    pdf = get_book_dir(book_id) / "source.pdf"
    if not pdf.exists():
        raise HTTPException(
            404,
            "The PDF file of this book is missing from the vault. "
            "Upload the same PDF again to restore it.",
        )
    return FileResponse(pdf, media_type="application/pdf")

@router.post("/books", status_code=202)
def upload_book(file: UploadFile, background: BackgroundTasks, response: Response):
    filename = file.filename or "book.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file.")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_pdf = Path(tmp) / "upload.pdf"
        with open(tmp_pdf, "wb") as out:
            shutil.copyfileobj(file.file, out)
        digest = file_hash(tmp_pdf)                  # contents, not the file name
        existing = find_by_hash(digest)
        if existing:
            restored = False
            if not (existing / "source.pdf").exists():
               shutil.copy2(tmp_pdf, existing / "source.pdf")   # same hash, so same book
               restored = True
            response.status_code = 200
            return {**with_shelf(read_meta(existing)), "duplicate": True, "restored": restored}

        book_dir = create_book(tmp_pdf, digest, _quick_title(tmp_pdf, filename))
        meta = read_meta(book_dir)
        meta["status"] = "ingesting"
        write_meta(book_dir, meta)
        background.add_task(ingest_book, book_dir)
        return meta


@router.post("/books/{book_id}/reindex", status_code=202)
def reindex(book_id: str, background: BackgroundTasks):
    book_dir = get_book_dir(book_id)
    meta = read_meta(book_dir)
    meta["status"] = "ingesting"
    write_meta(book_dir, meta)
    background.add_task(ingest_book, book_dir)
    return meta


class ShelfBody(BaseModel):
    shelf: Literal["reading", "completed"]


@router.put("/books/{book_id}/shelf")
def put_shelf(book_id: str, body: ShelfBody):
    book_dir = get_book_dir(book_id)
    if read_meta(book_dir).get("status") not in ("ready", "error"):
        # the ingest job rewrites book.json while it runs; wait for it to finish
        raise HTTPException(409, "Wait until this book has finished processing.")
    return set_shelf(book_dir, body.shelf)
