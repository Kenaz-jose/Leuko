from __future__ import annotations

import time
from app.vault.books import read_meta
import json
import threading

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from app.agents.coach import give_feedback
from app.agents.simple import answer_question
from app.agents.reader import explain_page, update_state
from app.api.deps import get_book_dir, get_ready_book_dir
from app.ingest.outline import headings_for_page, load_outline
from app.index.state import load_state, save_state
from app.index.vector_store import get_page_chunks
from app.vault.highlights import add_highlight, delete_highlight, list_highlights, set_note
from app.vault.notes import list_doubt_notes, save_doubt_note

router = APIRouter(tags=["study"])

# The reading notes depend on the order pages are explained, and one local model answers
# one request at a time anyway, so explanations run one after another.
STATE_LOCK = threading.Lock()


class DoubtRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    pdf_page: int | None = Field(default=None, ge=1)
    guess: str | None = Field(default=None, max_length=2000)
    previous: str | None = Field(default=None, max_length=2000)  # the doubt asked before this one

class HighlightRequest(BaseModel):
    pdf_page: int = Field(ge=1)
    quote: str = Field(min_length=3, max_length=1500)
    note: str = Field(default="", max_length=1000)


class HighlightNote(BaseModel):
    note: str = Field(max_length=1000)


@router.get("/books/{book_id}/highlights")
def saved_highlights(book_id: str):
    return list_highlights(get_book_dir(book_id))


@router.post("/books/{book_id}/highlights")
def new_highlight(book_id: str, body: HighlightRequest):
    book_dir = get_ready_book_dir(book_id)
    chunks = get_page_chunks(book_dir / ".index", body.pdf_page)
    printed = chunks[0]["printed_page"] if chunks else ""
    return add_highlight(book_dir, body.pdf_page, printed, body.quote, body.note)


@router.patch("/books/{book_id}/highlights/{highlight_id}")
def edit_highlight(book_id: str, highlight_id: str, body: HighlightNote):
    if not set_note(get_book_dir(book_id), highlight_id, body.note):
        raise HTTPException(404, "That highlight no longer exists (was it removed in Obsidian?).")
    return {"ok": True}


@router.delete("/books/{book_id}/highlights/{highlight_id}")
def remove_highlight(book_id: str, highlight_id: str):
    if not delete_highlight(get_book_dir(book_id), highlight_id):
        raise HTTPException(404, "That highlight no longer exists.")
    return {"ok": True}


@router.get("/books/{book_id}/explanations")
def explained_pages(book_id: str):
    folder = get_book_dir(book_id) / ".index" / "explanations"
    return sorted(int(f.stem[1:]) for f in folder.glob("p*.json") if f.stem[1:].isdigit())


@router.get("/books/{book_id}/doubts")
def saved_doubts(book_id: str):
    return list_doubt_notes(get_book_dir(book_id))

@router.get("/books/{book_id}/pages/{pdf_page}/explanation")
def page_explanation(book_id: str, pdf_page: int = PathParam(ge=1), refresh: bool = False):
    index_dir = get_ready_book_dir(book_id) / ".index"
    cache = index_dir / "explanations" / f"p{pdf_page:04d}.json"
    if cache.exists() and not refresh:
        return {**json.loads(cache.read_text(encoding="utf-8")), "cached": True}

    with STATE_LOCK:
        state = load_state(index_dir)
        outline = load_outline(index_dir)
        headings = headings_for_page(outline, pdf_page) if outline else []
        result = explain_page(index_dir, pdf_page, state, headings)
        if result is None:
            raise HTTPException(404, "This page has no extractable text (blank, figure-only or scanned).")
        save_state(index_dir, update_state(state, result))
        data = result.to_dict()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return {**data, "cached": False}


@router.post("/books/{book_id}/doubts")
def ask_doubt(book_id: str, body: DoubtRequest):
    book_dir = get_ready_book_dir(book_id)
    result = answer_question(book_dir / ".index", body.question, body.pdf_page,
                             (body.previous or "").strip()).to_dict()
    result["guess"] = (body.guess or "").strip()
    result["feedback"] = ""
    if result["guess"] and result["covered"]:
        try:
            result["feedback"] = give_feedback(body.question, result["guess"], result)
        except Exception:
            pass      # the answer matters more than the feedback
    try:
        result["note"] = save_doubt_note(book_dir, result).name
    except Exception:
        result["note"] = None      # a failed save must never lose the answer
    return result

from app.vault.my_concepts import read_concept, save_concept


class ConceptRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    words: str = Field(min_length=10, max_length=4000)
    link_to: str = Field(default="", max_length=60)
    why: str = Field(default="", max_length=300)


@router.get("/books/{book_id}/concept")
def get_concept(book_id: str, name: str):
    return read_concept(get_book_dir(book_id), name)


@router.put("/books/{book_id}/concept")
def put_concept(book_id: str, body: ConceptRequest):
    return save_concept(get_book_dir(book_id), body.name, body.words, body.link_to, body.why)


@router.delete("/books/{book_id}")
def delete_book(book_id: str):
    """Moves the book's folder to <vault>/.trash, so a wrong click can be undone."""
    folder = get_book_dir(book_id)
    if read_meta(folder).get("status") in {"queued", "parsing", "embedding", "ocr", "fetching", "transcribing", "processing"}:
        raise HTTPException(409, "This is still processing. Delete it once it has finished.")
    trash = folder.parent.parent / ".trash"
    trash.mkdir(exist_ok=True)
    folder.rename(trash / f"{folder.name}-{int(time.time())}")
    return {"ok": True}
