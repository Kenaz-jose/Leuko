"""Explore connections: start from a concept, a question, or any typed idea and see what is
closest to it across every material of a collection.

Three lists come back: passages from the books and videos (with where to open them), concept
notes, and questions asked so far. Nothing here writes to the vault.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from app.agents.collection_doubt import _label, _search_index, _video_start
from app.config import settings
from app.ingest.embedder import embed_query
from app.vault.bridges import (
    EMBED_CHARS, EXCERPT_CHARS, BridgeError, Item, _already_linked, _attach_vectors, _body, _cos,
    _targets, concept_items,
)
from app.vault.collections import (
    _doubt_files, find_collection_dir, member_dirs, read_collection,
)

NOTE_FLOOR = 0.50         # closeness a note needs to be listed
NOTES_SHOWN = 6
PASSAGES_PER_MATERIAL = 3
PASSAGES_SHOWN = 12
MIN_TEXT = 3


def _doubt_title(path: Path, raw: str) -> str:
    front_less = re.sub(r"\A---\n.*?\n---\n", "", raw.replace("\r\n", "\n"), flags=re.DOTALL)
    m = re.search(r"^#\s+(.+?)\s*$", front_less, re.MULTILINE)
    if m:
        return m.group(1)[:140]
    return re.sub(r"^p\d+-", "", path.stem).replace("-", " ")[:140]


def doubt_items(collection_id: str) -> list[Item]:
    """Questions asked across the collection, plus every material's own doubts."""
    cdir = find_collection_dir(collection_id)
    vault = Path(settings.vault_dir)
    sources: list[tuple[Path, str, str]] = []
    if cdir and (cdir / "doubts").exists():
        sources += [(f, "collection", "Whole collection") for f in (cdir / "doubts").glob("*.md")]
    for d, meta in member_dirs(collection_id):
        sources += [(f, meta["id"], meta.get("title", d.name)) for f in _doubt_files(d)]

    items = []
    for f, material_id, material in sources:
        try:
            raw = f.read_text(encoding="utf-8")
        except OSError:
            continue
        body = _body(raw)
        if len(body) < 10:
            continue
        title = _doubt_title(f, raw)
        items.append(Item(
            id=f.relative_to(vault).as_posix(), path=f, name=title, material_id=material_id,
            material=material, text=f"{title}. {body[:EMBED_CHARS // 2]}",
            excerpt=body[:EXCERPT_CHARS], links=_targets(raw),
        ))
    return items


def list_starting_points(collection_id: str) -> dict:
    if find_collection_dir(collection_id) is None:
        raise BridgeError("That collection no longer exists.")
    side = lambda i: {"id": i.id, "name": i.name, "material": i.material}  # noqa: E731
    return {
        "concepts": sorted((side(i) for i in concept_items(collection_id)), key=lambda x: x["name"].lower()),
        "doubts": sorted((side(i) for i in doubt_items(collection_id)), key=lambda x: x["name"].lower()),
    }


def _obsidian_link(item: Item) -> str:
    vault = Path(settings.vault_dir)
    return f"obsidian://open?vault={quote(vault.name)}&file={quote(item.id.removesuffix('.md'))}"


def _note(item: Item, score: float, start: Item | None) -> dict:
    return {
        "id": item.id, "name": item.name, "material": item.material, "excerpt": item.excerpt,
        "score": round(score, 3), "obsidian": _obsidian_link(item),
        "linked": bool(start and _already_linked(start, item)),
    }


def _closest(start_vec: list[float], pool: list[Item], start: Item | None) -> list[dict]:
    scored = sorted(
        ((_cos(start_vec, i.vec), i) for i in pool if not (start and i.id == start.id)),
        key=lambda t: t[0], reverse=True,
    )
    return [_note(i, sc, start) for sc, i in scored if sc >= NOTE_FLOOR][:NOTES_SHOWN]


def _passages(collection_id: str, query_vec: list[float]) -> tuple[list[dict], list[str]]:
    found, warnings = [], []
    for d, meta in member_dirs(collection_id):
        if meta.get("status") != "ready" or not (d / ".index" / "chunks.lance").exists():
            continue
        try:
            hits = _search_index(d / ".index", query_vec, PASSAGES_PER_MATERIAL)
        except Exception as e:
            warnings.append(f'Could not search "{meta.get("title")}" ({type(e).__name__}).')
            continue
        for h in hits:
            video = meta.get("kind") == "video"
            start = _video_start(d, h["pdf_page"]) if video else None
            found.append({
                "book_id": meta["id"], "book_title": meta["title"], "kind": "video" if video else "pdf",
                "pdf_page": h["pdf_page"], "label": _label(meta, h), "start": start,
                "text": h["text"][:420], "distance": round(float(h["_distance"]), 3),
            })
    found.sort(key=lambda p: p["distance"])
    return found[:PASSAGES_SHOWN], warnings


def explore(collection_id: str, kind: str, ref: str) -> dict:
    """kind is "concept" or "doubt" (ref = the note's path) or "text" (ref = what the student typed)."""
    if find_collection_dir(collection_id) is None:
        raise BridgeError("That collection no longer exists.")

    concepts = concept_items(collection_id)
    doubts = doubt_items(collection_id)
    start: Item | None = None
    if kind == "text":
        text = re.sub(r"\s+", " ", ref).strip()
        if len(text) < MIN_TEXT:
            raise BridgeError("Type an idea of a few words, or pick a concept or question.")
        label = text
    elif kind in ("concept", "doubt"):
        start = next((i for i in (concepts if kind == "concept" else doubts) if i.id == ref), None)
        if start is None:
            raise BridgeError("That note is no longer in this collection. Refresh the list.")
        text, label = start.text, start.name
    else:
        raise BridgeError("Unknown starting point.")

    if concepts:
        _attach_vectors(collection_id, concepts, "concept_vectors.json")
    if doubts:
        _attach_vectors(collection_id, doubts, "doubt_vectors.json")

    query_vec = embed_query(text[:EMBED_CHARS])
    start_vec = start.vec if start and start.vec else query_vec
    passages, warnings = _passages(collection_id, query_vec)
    return {
        "start": {"kind": kind, "id": start.id if start else None, "label": label},
        "passages": passages,
        "concepts": _closest(start_vec, concepts, start),
        "doubts": _closest(start_vec, doubts, start),
        "warnings": warnings,
    }
