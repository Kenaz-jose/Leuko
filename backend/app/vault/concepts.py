from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from app.core.ids import slugify
from app.vault.books import read_meta

# one-word names that would link almost every note to each other
GENERIC = {"system", "energy", "heat", "force", "field", "charge", "work", "equation",
           "formula", "value", "example", "problem", "chapter", "section", "page"}
_LOCK = threading.Lock()


def clean_concepts(names: list[str]) -> list[tuple[str, str]]:
    """(slug, title) pairs: at most 3, no duplicates, no generic words."""
    seen, out = set(), []
    for name in names:
        title = " ".join(re.sub(r"[\[\]|#^]", " ", name).split())   # these break [[links]]
        if not title or len(title) > 40 or not re.search(r"[A-Za-z0-9]", title):
            continue
        slug = slugify(title)
        if slug in GENERIC or slug in seen:
            continue
        seen.add(slug)
        out.append((slug, title))
    return out[:3]


def _existing(folder: Path, slug: str) -> str | None:
    # "dielectrics" should reuse an existing "dielectric" note, and the other way round
    for candidate in (slug, slug + "s", slug[:-1] if slug.endswith("s") else None):
        if candidate and (folder / f"{candidate}.md").exists():
            return candidate
    return None


def resolve_concepts(book_dir: Path, names: list[str]) -> list[tuple[str, str]]:
    folder = book_dir / "concepts"
    out: dict[str, str] = {}
    for slug, title in clean_concepts(names):
        out.setdefault(_existing(folder, slug) or slug, title)
    return list(out.items())


def record_doubt(book_dir: Path, note_path: Path, concepts: list[tuple[str, str]],
                 question: str, page_label: str) -> None:
    """Add a backlink to this doubt in each concept note, creating the note if needed."""
    if not concepts:
        return
    folder = book_dir / "concepts"
    folder.mkdir(parents=True, exist_ok=True)
    label = " ".join(re.sub(r"[\[\]|#^]", " ", question).split())
    line = f"- [[books/{book_dir.name}/doubts/{note_path.stem}|{label}]] ({page_label})"
    book_id = read_meta(book_dir)["id"]

    with _LOCK:
        for slug, title in concepts:
            path = folder / f"{slug}.md"
            if not path.exists():
                header = (
                    "---\ntype: concept\n"
                    f"name: {json.dumps(title, ensure_ascii=False)}\n"
                    "aliases: []\n"
                    f"book: {json.dumps(book_id)}\n"
                    "---\n\n"
                    f"# {title}\n\n## Asked about in\n"
                )
                tmp = path.with_suffix(".tmp")
                tmp.write_text(header, encoding="utf-8")
                os.replace(tmp, path)
            text = path.read_text(encoding="utf-8")
            if note_path.stem in text:                # never add the same link twice
                continue
            with path.open("a", encoding="utf-8") as f:
                f.write(("" if text.endswith("\n") else "\n") + line + "\n")