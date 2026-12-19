"""Shared note header fields, so every note carries its type, chapter and tags.

Obsidian's graph colours nodes by tag or folder path, so these fields are what the
graph colours (a later step) are built on. This file imports nothing from the app,
so any writer can use it without circular imports.
"""
from __future__ import annotations

import json
import re

TYPES = ("chapter", "concept", "doubt", "highlights", "bridge", "summary", "study-note")

_HEADER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
_FOLDER_TYPE = {"concepts": "concept", "doubts": "doubt", "highlights": "highlights",
                "notes": "study-note", "bridges": "bridge"}


def chapter_code(chapter: str) -> str:
    """'ch08-capacitance' -> 'ch08'; 'general' stays 'general'."""
    return chapter.split("-")[0]


def tags_for(type_: str, chapter: str) -> list[str]:
    return [type_, chapter_code(chapter)]


def fm_lines(type_: str, chapter: str) -> list[str]:
    """The `chapter:` and `tags:` header lines (JSON values are valid YAML)."""
    return [f"chapter: {json.dumps(chapter)}",
            f"tags: {json.dumps(tags_for(type_, chapter), ensure_ascii=False)}"]


def _infer_type(header: str, folder: str, stem: str, chapter: str) -> str | None:
    m = re.search(r"(?m)^type:\s*[\"']?([\w-]+)[\"']?\s*$", header)
    if m:
        return m.group(1)
    if stem == chapter:
        return "chapter"
    return _FOLDER_TYPE.get(folder)


def add_missing_fields(text: str, chapter: str, folder: str, stem: str) -> str | None:
    """The note text with `chapter:` and `tags:` added to its header, or None when
    there is nothing to change. A note with no header is never touched."""
    m = _HEADER.match(text)
    if not m:
        return None
    header = m.group(1)
    type_ = _infer_type(header, folder, stem, chapter)
    if type_ is None:
        return None

    has_chapter = re.search(r"(?m)^chapter:", header) is not None
    has_tags = re.search(r"(?m)^tags:", header) is not None
    has_type = re.search(r"(?m)^type:", header) is not None
    wanted = [l for l in fm_lines(type_, chapter)
              if not (l.startswith("chapter:") and has_chapter)
              and not (l.startswith("tags:") and has_tags)]
    if has_type and not wanted:
        return None
    if not has_type:
        wanted = [f"type: {type_}", *wanted]

    lines = header.split("\n")
    at = next((i + 1 for i, l in enumerate(lines) if l.startswith("type:")), len(lines))
    lines[at:at] = wanted
    return f"---\n" + "\n".join(lines) + "\n---\n" + text[m.end():]
