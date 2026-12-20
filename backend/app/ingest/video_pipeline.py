"""Turns a video book folder into index chunks, reusing the PDF index code unchanged.

Mapping: segment number -> pdf_page, timestamp label ("12:34") -> printed_page.
So retrieval, get_page_chunks and the doubt agent keep working; only the label changes.
"""
from __future__ import annotations

from pathlib import Path

from app.ingest.chunker import MAX_CHARS, SENTENCE_SPLIT, Chunk, _pack
from app.ingest.video import (
    Transcript, TranscriptError, load_transcript, save_transcript,
    transcript_from_subtitles, transcript_from_url,
)

SUBTITLE_NAMES = ("subtitles.srt", "subtitles.vtt")


def get_transcript(book_dir: Path, meta: dict) -> Transcript:
    """Reuse the saved transcript if there is one (it survives a deleted .index/ only if
    kept in the book folder), else fetch it from captions or the uploaded subtitle file."""
    saved = book_dir / "transcript.json"
    if saved.exists():
        return load_transcript(book_dir)
    url = meta.get("source_url")
    subs = next((book_dir / n for n in SUBTITLE_NAMES if (book_dir / n).exists()), None)
    if subs:
        t = transcript_from_subtitles(subs, url)
    elif url:
        t = transcript_from_url(url)
    else:
        raise TranscriptError("This video book has no link and no subtitle file.")
    save_transcript(t, book_dir)          # kept beside book.json, so rebuilding the index needs no network
    return t


def transcript_chunks(t: Transcript, key: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    for seg in t.segments:
        for i, piece in enumerate(_pack(SENTENCE_SPLIT.split(seg.text), MAX_CHARS)):
            chunks.append(
                Chunk(
                    chunk_id=f"{key[:8]}-p{seg.n:04d}-{i:02d}",
                    pdf_page=seg.n,
                    printed_page=seg.label,
                    text=piece,
                )
            )
    return chunks
