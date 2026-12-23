"""Concept map: one idea in the middle and its closest neighbours, each with the reason it is there.

Read-only. Uses links already in the notes and the cached note vectors, so no chat model is needed.
"""
from __future__ import annotations

import re

from app.vault.bridges import BridgeError, _already_linked, _attach_vectors, _cos, _targets, concept_items
from app.vault.collections import _key
from app.vault.ideas import _obsidian_link, doubt_items

SIMILAR_FLOOR = 0.55
MAX_NEIGHBOURS = 8
MAX_DOUBTS = 3
SAME_QUESTION = 0.93      # two questions this close are one question worded differently
FILLER = {"a", "an", "the", "of", "to"}


def _name_key(name: str) -> str:
    """"Define capacitance ?" and "define capacitance" match; so do "charge-to-voltage" and "charge-voltage"."""
    words = [w for w in re.split(r"[\W_]+", name.casefold()) if w]
    return " ".join(w for w in words if w not in FILLER) or name.casefold()


def _evidence(a, b) -> list[dict]:
    """The lines in either note that link to the other: the reason behind a solid line."""
    out = []
    for src, dst in ((a, b), (b, a)):
        try:
            text = src.path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            if _targets(line) & {dst.path.stem.casefold(), dst.id.removesuffix(".md").casefold()}:
                shown = re.sub(r"\[\[([^\]|]+\|)?([^\]]+)\]\]", r"\2", line).strip("-> ")
                out.append({"note": src.name, "line": shown[:300]})
    return out[:3]


def concept_map(collection_id: str, center_id: str) -> dict:
    concepts, doubts = concept_items(collection_id), doubt_items(collection_id)
    center = next((i for i in concepts + doubts if i.id == center_id), None)
    if center is None:
        raise BridgeError("That note is no longer in this collection. Pick another idea.")
    if concepts:
        _attach_vectors(collection_id, concepts, "concept_vectors.json")
    if doubts:
        _attach_vectors(collection_id, doubts, "doubt_vectors.json")

    doubt_ids = {d.id for d in doubts}

    def node(item, why, score):
        return {"id": item.id, "name": item.name, "material": item.material, "excerpt": item.excerpt,
                "kind": "doubt" if item.id in doubt_ids else "concept", "why": why,
                "score": round(score, 3), "obsidian": _obsidian_link(item)}

    found = []
    for item in concepts + doubts:
        if item.id == center.id:
            continue
        score = _cos(center.vec, item.vec)
        if _already_linked(center, item):
            found.append((0, -score, node(item, "linked", score)))
        elif item.id not in doubt_ids and _key(item.path.stem) == _key(center.path.stem):
            found.append((1, -score, node(item, "same_name", score)))
        elif score >= SIMILAR_FLOOR:
            found.append((2, -score, node(item, "similar", score)))

    by_id = {i.id: i for i in concepts + doubts}

    def repeats(a, b):
        """True when b would only show the same thing as a again."""
        if (a.id in doubt_ids) != (b.id in doubt_ids):
            return False
        if a.id in doubt_ids:
            return _name_key(a.name) == _name_key(b.name) or _cos(a.vec, b.vec) >= SAME_QUESTION
        return _name_key(a.name) == _name_key(b.name)

    neighbours, shown, asked = [], [], 0
    for _, _, n in sorted(found, key=lambda t: t[:2]):      # linked notes first, so they are the copy kept
        item = by_id[n["id"]]
        # a same-named concept in another material is a real connection, not a copy of the center
        other_material = n["kind"] == "concept" and item.material_id != center.material_id
        if (not other_material and repeats(center, item)) or any(repeats(s, item) for s in shown):
            continue
        if n["kind"] == "doubt":
            if asked >= MAX_DOUBTS:
                continue
            asked += 1
        neighbours.append(n)
        shown.append(item)
        if len(neighbours) == MAX_NEIGHBOURS:
            break
    for n in neighbours:
        n["evidence"] = _evidence(center, by_id[n["id"]]) if n["why"] == "linked" else []
    return {"center": node(center, "center", 1.0), "neighbours": neighbours}
