"""Suggested bridges: concept notes in different materials of a collection that talk about
the same idea but are not linked yet.

Nothing is linked automatically. The student sees both passages and chooses. Accepting writes
one "Related" block at the end of each of the two notes, between markers, so the student's
own text is never rewritten and the block can be undone.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.config import settings
from app.core.errors import StudyAssistantError
from app.ingest.embedder import embed_documents
from app.vault.collections import (
    BEGIN, END, _concept_files, _key, _link, find_collection_dir, member_dirs, read_collection,
)

R_BEGIN, R_END = "<!-- leuko:related:begin -->", "<!-- leuko:related:end -->"
MIN_SCORE = 0.60          # cosine similarity needed to suggest a pair
MAX_BRIDGES = 12
MAX_PER_NOTE = 2          # one broad concept must not fill the whole list
MIN_BODY_CHARS = 15       # a note with no real text cannot be judged
EMBED_CHARS = 800
EXCERPT_CHARS = 240


class BridgeError(StudyAssistantError):
    """Shown to the student as is."""


@dataclass
class Item:
    id: str                     # path inside the vault
    path: Path
    name: str
    material_id: str
    material: str
    text: str                   # what gets embedded
    excerpt: str                # what the student sees
    links: set[str] = field(default_factory=set)   # note names this note already links to
    vec: list[float] = field(default_factory=list)


# ---------------------------------------------------------------- reading notes

_FRONT = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_BLOCKS = re.compile(rf"{re.escape(BEGIN)}.*?{re.escape(END)}|{re.escape(R_BEGIN)}.*?{re.escape(R_END)}", re.DOTALL)
_WIKI = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")


def _body(raw: str) -> str:
    text = _FRONT.sub("", raw.replace("\r\n", "\n"))
    text = _BLOCKS.sub("", text)
    text = _WIKI.sub(lambda m: m.group(2) or m.group(1).split("/")[-1], text)
    return re.sub(r"[#>*_`]+", " ", re.sub(r"\s+", " ", text)).strip()


def _targets(raw: str) -> set[str]:
    out = set()
    for m in _WIKI.finditer(raw):
        t = m.group(1).strip().removesuffix(".md")
        out.add(t.casefold())
        out.add(t.split("/")[-1].casefold())
    return out


def concept_items(collection_id: str) -> list[Item]:
    vault = Path(settings.vault_dir)
    items = []
    for d, meta in member_dirs(collection_id):
        for f in _concept_files(d):
            try:
                raw = f.read_text(encoding="utf-8")
            except OSError:
                continue
            body = _body(raw)
            if len(body) < MIN_BODY_CHARS:
                continue
            items.append(Item(
                id=f.relative_to(vault).as_posix(), path=f, name=f.stem.replace("_", " "),
                material_id=meta["id"], material=meta.get("title", d.name),
                text=f"{f.stem.replace('_', ' ')}. {body[:EMBED_CHARS]}", excerpt=body[:EXCERPT_CHARS],
                links=_targets(raw),
            ))
    return items


# ---------------------------------------------------------------- state and vectors

def _state_dir(collection_id: str) -> Path:
    cdir = find_collection_dir(collection_id)
    if cdir is None:
        raise BridgeError("That collection no longer exists.")
    d = cdir / ".index"           # hidden from Obsidian; can be deleted, vectors are rebuilt
    d.mkdir(exist_ok=True)
    return d


def _load(path: Path, default: dict) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _pair(a: str, b: str) -> str:
    return "||".join(sorted([a, b]))


def _attach_vectors(collection_id: str, items: list[Item], filename: str = "concept_vectors.json") -> None:
    """Embed only notes that are new or edited; everything else comes from the cache."""
    cache_file = _state_dir(collection_id) / filename
    cache = _load(cache_file, {})
    if cache.get("model") != settings.embedding_model:
        cache = {"model": settings.embedding_model, "items": {}}
    stored = cache["items"]
    hashes = {i.id: hashlib.sha1(i.text.encode()).hexdigest() for i in items}
    todo = [i for i in items if stored.get(i.id, {}).get("h") != hashes[i.id]]
    if todo:
        for item, vec in zip(todo, embed_documents([i.text for i in todo])):
            stored[item.id] = {"h": hashes[item.id], "vec": [round(x, 5) for x in vec]}
    cache["items"] = {i.id: stored[i.id] for i in items}        # forget deleted notes
    cache_file.write_text(json.dumps(cache), encoding="utf-8")
    for i in items:
        i.vec = stored[i.id]["vec"]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# ---------------------------------------------------------------- suggestions

def _already_linked(a: Item, b: Item) -> bool:
    def points_to(src: Item, dst: Item) -> bool:
        return dst.id.removesuffix(".md").casefold() in src.links or dst.path.stem.casefold() in src.links
    return points_to(a, b) or points_to(b, a)


def find_bridges(collection_id: str, min_score: float = MIN_SCORE, limit: int = MAX_BRIDGES) -> dict:
    items = concept_items(collection_id)
    materials = {i.material_id for i in items}
    out = {"bridges": [], "concept_count": len(items), "material_count": len(materials)}
    if len(materials) < 2:
        return out                                     # nothing to bridge yet

    _attach_vectors(collection_id, items)
    state = _load(_state_dir(collection_id) / "bridges.json", {})
    decided = set(state.get("accepted", [])) | set(state.get("dismissed", []))

    candidates = []
    for n, a in enumerate(items):
        for b in items[n + 1:]:
            if a.material_id == b.material_id:
                continue
            if _key(a.path.stem) == _key(b.path.stem):  # same name: already tied by a shared concept note
                continue
            if _pair(a.id, b.id) in decided or _already_linked(a, b):
                continue
            score = _cos(a.vec, b.vec)
            if score >= min_score:
                candidates.append((score, a, b))
    candidates.sort(key=lambda c: c[0], reverse=True)

    used: dict[str, int] = {}
    for score, a, b in candidates:
        if used.get(a.id, 0) >= MAX_PER_NOTE or used.get(b.id, 0) >= MAX_PER_NOTE:
            continue
        used[a.id] = used.get(a.id, 0) + 1
        used[b.id] = used.get(b.id, 0) + 1
        side = lambda i: {"id": i.id, "name": i.name, "material": i.material, "excerpt": i.excerpt}  # noqa: E731
        out["bridges"].append({"a": side(a), "b": side(b), "score": round(score, 3)})
        if len(out["bridges"]) >= limit:
            break
    return out


# ---------------------------------------------------------------- accept, dismiss, undo

def _find_pair(collection_id: str, a_id: str, b_id: str) -> tuple[Item, Item]:
    """Only notes that really are concept notes of this collection can be touched."""
    by_id = {i.id: i for i in concept_items(collection_id)}
    if a_id == b_id or a_id not in by_id or b_id not in by_id:
        raise BridgeError("One of those notes is no longer in this collection. Refresh the suggestions.")
    a, b = by_id[a_id], by_id[b_id]
    if a.material_id == b.material_id:
        raise BridgeError("A bridge connects two different materials.")
    return a, b


def _related_label(other: Item) -> str:
    return f"{other.name} ({other.material})"


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".leuko-tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _edit_related(path: Path, line: str, add: bool) -> None:
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"{re.escape(R_BEGIN)}\n?(.*?){re.escape(R_END)}", text, re.DOTALL)
    lines = [ln for ln in (m.group(1).splitlines() if m else []) if ln.startswith("- ")]
    if add and line not in lines:
        lines.append(line)
    if not add:
        lines = [ln for ln in lines if ln != line]
    block = f"{R_BEGIN}\n## Related (Leuko)\n" + "\n".join(lines) + f"\n{R_END}" if lines else ""
    if m:
        text = text[: m.start()] + block + text[m.end():]
        if not block:
            text = text.rstrip("\n") + "\n"          # the block was the last thing in the note
    elif block:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    _write(path, text)


def _record(collection_id: str, key: str, bucket: str, add: bool) -> None:
    f = _state_dir(collection_id) / "bridges.json"
    state = _load(f, {})
    keys = [k for k in state.get(bucket, []) if k != key]
    state[bucket] = keys + [key] if add else keys
    f.write_text(json.dumps(state, indent=1), encoding="utf-8")


def accept_bridge(collection_id: str, a_id: str, b_id: str) -> dict:
    a, b = _find_pair(collection_id, a_id, b_id)
    _edit_related(a.path, f"- {_link(b.path, _related_label(b))}", add=True)
    _edit_related(b.path, f"- {_link(a.path, _related_label(a))}", add=True)
    _record(collection_id, _pair(a.id, b.id), "accepted", True)
    _record(collection_id, _pair(a.id, b.id), "dismissed", False)
    return {"linked": [a.id, b.id]}


def undo_bridge(collection_id: str, a_id: str, b_id: str) -> dict:
    a, b = _find_pair(collection_id, a_id, b_id)
    _edit_related(a.path, f"- {_link(b.path, _related_label(b))}", add=False)
    _edit_related(b.path, f"- {_link(a.path, _related_label(a))}", add=False)
    _record(collection_id, _pair(a.id, b.id), "accepted", False)
    return {"unlinked": [a.id, b.id]}


def dismiss_bridge(collection_id: str, a_id: str, b_id: str) -> dict:
    """The student says these are not related: never suggest the pair again."""
    a, b = _find_pair(collection_id, a_id, b_id)
    _record(collection_id, _pair(a.id, b.id), "dismissed", True)
    return {"dismissed": [a.id, b.id]}
