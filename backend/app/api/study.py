from __future__ import annotations

import json
import threading

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from app.agents.coach import give_feedback
from app.agents.doubt import answer_doubt
from app.agents.reader import explain_page, update_state
from app.api.deps import get_book_dir, get_ready_book_dir
from app.ingest.outline import headings_for_page, load_outline
from app.index.state import load_state, save_state
from app.vault.notes import list_doubt_notes, save_doubt_note

router = APIRouter(tags=["study"])

# The reading notes depend on the order pages are explained, and one local model answers
# one request at a time anyway, so explanations run one after another.
STATE_LOCK = threading.Lock()


class DoubtRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    pdf_page: int | None = Field(default=None, ge=1)
    guess: str | None = Field(default=None, max_length=2000)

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
    result = answer_doubt(book_dir / ".index", body.question, body.pdf_page).to_dict()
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
