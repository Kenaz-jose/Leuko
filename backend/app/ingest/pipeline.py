from __future__ import annotations

import threading

from datetime import datetime, timezone
from pathlib import Path

from app.core.errors import StudyAssistantError
from app.index.vector_store import build_index
from app.ingest.chunker import chunk_book
from app.ingest.ocr import make_searchable
from app.ingest.outline import build_outline, save_outline
from app.ingest.parser import parse_pdf
from app.vault.books import books_root, read_meta, write_meta

PROGRESS: dict[str, dict] = {}      # book id -> {"done": n, "total": n}, only while embedding


_LOCK = threading.Lock()
ACTIVE: set[str] = set()


def _ocr(book_dir: Path, book_id: str, stage) -> bool:
    """Scanned book: read it with OCR first. True if a searchable copy was made."""
    return make_searchable(
        book_dir,
        lambda done, total: PROGRESS.__setitem__(book_id, {"done": done, "total": total}),
        on_start=lambda: stage("ocr"),
    )


def ingest_book(book_dir: Path) -> None:
    meta = read_meta(book_dir)
    book_id = meta["id"]
    with _LOCK:
        if book_id in ACTIVE:           # already running, e.g. two requests noticed the same gap
            return
        ACTIVE.add(book_id)
    pdf, index_dir = book_dir / "source.pdf", book_dir / ".index"

    def stage(status: str, **extra) -> None:
        meta.pop("error", None)
        meta.update(status=status, **extra)
        write_meta(book_dir, meta)

    try:
        stage("parsing")
        if meta.get("kind") != "video" and _ocr(book_dir, book_id, stage):
            stage("parsing")
        index_dir.mkdir(exist_ok=True)
        if meta.get("kind") == "video":
            # a video is a book whose pages are ~1 minute transcript segments
            from app.ingest.video_pipeline import get_transcript, transcript_chunks
            transcript = get_transcript(book_dir, meta)
            chunks = transcript_chunks(transcript, meta["id"])
            page_count = len(transcript.segments)
            extra = {"duration": transcript.duration, "video_id": transcript.video_id}
        else:
            book = parse_pdf(pdf)
            chunks = chunk_book(book)
            save_outline(build_outline(pdf, book), index_dir)
            page_count = book.page_count
            extra = {}

        stage("embedding", pdf_pages=page_count, chunk_count=len(chunks), **extra)
        build_index(
            chunks, index_dir,
            on_progress=lambda done, total: PROGRESS.__setitem__(book_id, {"done": done, "total": total}),
        )
        stage("ready", ingested_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    except StudyAssistantError as e:
        stage("error", error=str(e))
    except Exception as e:                        # never leave a book stuck in "embedding"
        stage("error", error=f"Unexpected error: {e}")
    finally:
        PROGRESS.pop(book_id, None)
        with _LOCK:
            ACTIVE.discard(book_id)


def ensure_index(book_dir: Path) -> bool:
    """True if the index is usable. Otherwise start a rebuild in the background and return False."""
    if (book_dir / ".index" / "chunks.lance").exists():
        return True
    threading.Thread(target=ingest_book, args=(book_dir,), daemon=True).start()
    return False


def resume_unfinished() -> None:
    """On startup: finish interrupted ingests and rebuild any deleted .index/."""
    for d in sorted(books_root().iterdir()):
        if not (d / "book.json").exists():
            continue
        status = read_meta(d).get("status")
        interrupted = status in ("ingesting", "parsing", "ocr", "embedding")
        index_missing = status == "ready" and not (d / ".index" / "chunks.lance").exists()
        if interrupted or index_missing:
            ingest_book(d)