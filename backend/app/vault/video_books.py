from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.core.ids import book_id_from_hash, slugify
from app.vault.books import books_root, write_meta


def create_video_book(video_id: str, digest: str, title: str) -> Path:
    """Same folder layout as a PDF book, minus the PDF. `file_hash` is a hash of the video id,
    so adding the same video twice is caught by the existing find_by_hash()."""
    book_id = book_id_from_hash(digest)
    book_dir = books_root() / f"{slugify(title)}-{book_id}"
    book_dir.mkdir(parents=True)
    write_meta(
        book_dir,
        {
            "id": book_id,
            "title": title,
            "file_hash": digest,
            "kind": "video",
            "video_id": video_id,
            "source_url": f"https://www.youtube.com/watch?v={video_id}",
            "status": "ingesting",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    )
    return book_dir
