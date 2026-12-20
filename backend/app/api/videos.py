from __future__ import annotations

import hashlib
import json

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import get_book_dir
from app.ingest.pipeline import ingest_book
from app.ingest.video import extract_video_id, fetch_title, parse_subtitles
from app.ingest.video_pipeline import SUBTITLE_NAMES
from app.vault.books import find_by_hash, read_meta, with_shelf, write_meta
from app.vault.video_books import create_video_book

router = APIRouter(tags=["videos"])

BUSY = ("ingesting", "parsing", "embedding")
MAX_SUBTITLE_BYTES = 5_000_000


class VideoBody(BaseModel):
    url: str = Field(min_length=5, max_length=300)


@router.post("/videos", status_code=202)
def add_video(body: VideoBody, background: BackgroundTasks, response: Response):
    video_id = extract_video_id(body.url)             # TranscriptError -> a clear 422 message
    digest = hashlib.sha256(f"youtube:{video_id}".encode()).hexdigest()
    existing = find_by_hash(digest)
    if existing:
        response.status_code = 200
        return {**with_shelf(read_meta(existing)), "duplicate": True}
    book_dir = create_video_book(video_id, digest, fetch_title(video_id))
    background.add_task(ingest_book, book_dir)       # fetches captions, splits, embeds
    return read_meta(book_dir)


@router.post("/videos/{book_id}/subtitles", status_code=202)
def upload_subtitles(book_id: str, file: UploadFile, background: BackgroundTasks):
    """For videos without usable captions: the student uploads a .srt or .vtt file."""
    book_dir = get_book_dir(book_id)
    meta = read_meta(book_dir)
    if meta.get("kind") != "video":
        raise HTTPException(400, "Subtitles can only be added to a video.")
    if meta.get("status") in BUSY:
        raise HTTPException(409, "Wait until this video has finished processing.")

    name = (file.filename or "").lower()
    ext = ".vtt" if name.endswith(".vtt") else ".srt" if name.endswith(".srt") else None
    if ext is None:
        raise HTTPException(400, "Please upload a .srt or .vtt subtitle file.")
    raw = file.file.read(MAX_SUBTITLE_BYTES + 1)
    if len(raw) > MAX_SUBTITLE_BYTES:
        raise HTTPException(400, "That subtitle file is too large.")

    parse_subtitles(raw.decode("utf-8", errors="replace"))   # check it reads before replacing anything

    for old in (*SUBTITLE_NAMES, "transcript.json"):
        (book_dir / old).unlink(missing_ok=True)
    (book_dir / f"subtitles{ext}").write_bytes(raw)
    meta.pop("error", None)
    meta["status"] = "ingesting"
    write_meta(book_dir, meta)
    background.add_task(ingest_book, book_dir)
    return meta


@router.get("/books/{book_id}/transcript")
def get_transcript_json(book_id: str):
    saved = get_book_dir(book_id) / "transcript.json"
    if not saved.exists():
        raise HTTPException(404, "This book has no transcript yet.")
    return json.loads(saved.read_text(encoding="utf-8"))
