from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from app.core.ids import slugify
from app.vault.books import read_meta
from app.vault.chapters import chapter_of, find_concept, link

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


def resolve_concepts(book_dir: Path, names: list[str]) -> list[tuple[str, str]]:
    out: dict[str, str] = {}
    for slug, title in clean_concepts(names):
        found = find_concept(book_dir, slug)
        out.setdefault(found.stem if found else slug, title)
    return list(out.items())


def record_doubt(book_dir: Path, note_path: Path, concepts: list[tuple[str, str]],
                 question: str, page_label: str) -> None:
    """Add a backlink to this doubt in each concept note, creating the note if needed."""
    if not concepts:
        return
    label = " ".join(re.sub(r"[\[\]|#^]", " ", question).split())
    line = f"- {link(book_dir, note_path, label)} ({page_label})"

    with _LOCK:
        for slug, _ in concepts:
            path = find_concept(book_dir, slug)
            if not path or chapter_of(path) != chapter_of(note_path):
                continue            # other chapters are joined only by the student
            text = path.read_text(encoding="utf-8")
            if note_path.stem in text:                # never add the same link twice
                continue
            with path.open("a", encoding="utf-8") as f:
                f.write(("" if text.endswith("\n") else "\n") + line + "\n")