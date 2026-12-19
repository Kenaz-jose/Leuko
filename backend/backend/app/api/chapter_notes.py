from __future__ import annotations

import json
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel

from app.agents.chapter_notes import (build_chapter_notes, capped, index_source, last_page_of,
                                      list_chapters)
from app.api.deps import get_ready_book_dir
from app.config import settings
from app.core.errors import LLMError
from app.ingest.outline import load_outline
from app.llm.client import complete
from app.vault.chapter_notes import save_chapter_notes
from app.vault.notes import list_doubt_notes

router = APIRouter(tags=["chapter-notes"])

# One job per (book, chapter). A local model answers one request at a time, so a job
# that runs while the student asks a doubt simply makes both a little slower.
JOBS: dict[tuple[str, str], dict] = {}
LOCK = threading.Lock()


class NotesRequest(BaseModel):
    force: bool = False          # true: forget the cache and ask the model again


def _chapters(book_dir: Path) -> list[dict]:
    outline = load_outline(book_dir / ".index")
    if not outline:
        raise HTTPException(409, "This book has no outline, so it cannot be split into chapters.")
    return list_chapters(outline.entries, last_page_of(book_dir, outline.entries))


def _count(book_dir: Path, chapter: str, folder: str) -> int:
    return len(list((book_dir / "chapters" / chapter / folder).glob("*.md")))


def _saved(book_dir: Path, chapter: str) -> dict | None:
    f = book_dir / ".index" / "chapter_notes" / chapter / "notes.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except (OSError, json.JSONDecodeError):
        return None


def _job(book_id: str, chapter: str) -> dict | None:
    return JOBS.get((book_id, chapter))


@router.get("/books/{book_id}/chapters")
def chapters(book_id: str):
    book_dir = get_ready_book_dir(book_id)
    out = []
    for c in _chapters(book_dir):
        saved = _saved(book_dir, c["name"])
        out.append({**c,
                    "generated_at": saved["generated_at"] if saved else None,
                    "counts": {"doubts": _count(book_dir, c["name"], "doubts"),
                               "concepts": _count(book_dir, c["name"], "concepts"),
                               "highlights": _count(book_dir, c["name"], "highlights")},
                    "job": _job(book_id, c["name"])})
    return out


@router.post("/books/{book_id}/chapters/{chapter}/notes")
def make_notes(book_id: str, chapter: str = PathParam(max_length=80), body: NotesRequest | None = None):
    book_dir = get_ready_book_dir(book_id)
    found = next((c for c in _chapters(book_dir) if c["name"] == chapter), None)
    if not found:
        raise HTTPException(404, "No such chapter in this book.")
    force = bool(body and body.force)
    key = (book_id, chapter)
    with LOCK:
        if (JOBS.get(key) or {}).get("state") == "running":
            return JOBS[key]
        JOBS[key] = {"state": "running", "done": 0, "total": 1, "label": "Starting…", "error": None}
    threading.Thread(target=_run, args=(book_dir, book_id, found, force), daemon=True).start()
    return JOBS[key]


def _run(book_dir: Path, book_id: str, chapter: dict, force: bool) -> None:
    job = JOBS[(book_id, chapter["name"])]

    def progress(done: int, total: int, label: str) -> None:
        job.update(done=done, total=total, label=label)

    try:
        outline = load_outline(book_dir / ".index")
        index_dir = book_dir / ".index"
        result = build_chapter_notes(index_dir, chapter, outline.entries, index_source(index_dir),
                                     settings.chat_model, capped(complete), progress, force)
        own = [d for d in list_doubt_notes(book_dir) if Path(d["path"]).parent.parent.name == chapter["name"]]
        save_chapter_notes(book_dir, result, own)
        job.update(state="done", done=job["total"], label="Done")
    except LLMError as e:
        job.update(state="error", error=f"{e} Progress is kept, so running it again continues from here.")
    except Exception as e:                          # a failed job must never take the server down
        job.update(state="error", error=f"Chapter notes failed: {e}")


@router.get("/books/{book_id}/chapters/{chapter}/notes")
def get_notes(book_id: str, chapter: str):
    book_dir = get_ready_book_dir(book_id)
    saved = _saved(book_dir, chapter)
    job = _job(book_id, chapter)
    if not saved and not job:
        raise HTTPException(404, "No notes for this chapter yet.")
    return {"notes": saved, "job": job}
