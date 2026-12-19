"""Colours for the Obsidian graph, generated from the vault itself.

  python -m app.vault.graph_colors [--mode chapters|types]

Obsidian colours NODES by search rules (a tag, a folder path). It has no setting for
colouring individual links: every link shares one colour. So this colours nodes only.

  chapters (default)  hue = the chapter, shade = the kind of note
                      (darkest: chapter page, then study notes, concepts, doubts,
                      lightest: highlights), so a chapter reads as one colour family.
  types               one fixed colour per kind of note, the same in every chapter.

It only edits the `colorGroups` entry of <vault>/.obsidian/graph.json. Your other graph
settings and any colour groups you made yourself are kept (yours stay first, so they win).
Obsidian reads this file when the graph opens: if it is already open, close the graph
view and open it again, or restart Obsidian.
"""
from __future__ import annotations

import colorsys
import json
import re
import sys
import zlib
from pathlib import Path

MODES = ("chapters", "types")
GOLDEN_ANGLE = 137.508          # consecutive chapters land far apart on the colour wheel

# (saturation, lightness) per kind of note, darkest first
TIERS = {
    "chapter": (0.85, 0.38),
    "study": (0.70, 0.50),      # summary, key concepts, common doubts
    "concept": (0.75, 0.62),
    "doubt": (0.80, 0.74),
    "highlights": (0.45, 0.84),
}
KINDS = {
    "chapter": ["chapter"],
    "study": ["summary", "key-concepts", "common-doubts"],
    "concept": ["concept"],
    "doubt": ["doubt"],
    "highlights": ["highlights"],
}
TYPE_COLORS = {                  # the "types" mode
    "chapter": "#9b59b6", "study": "#1abc9c", "concept": "#3498db",
    "doubt": "#e67e22", "highlights": "#f1c40f",
}
BRIDGE = "#e74c3c"              # reserved for notes that link two chapters
GREY = (0.0, 0.50)


def _rgb(h: float, s: float, l: float) -> int:
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360, l, s)
    return (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255)


def _from_hex(code: str) -> int:
    return int(code.lstrip("#"), 16)


def _group(query: str, rgb: int) -> dict:
    return {"query": query, "color": {"a": 1, "rgb": rgb}}


def chapter_hue(book_dir_name: str, chapter: str) -> float | None:
    """Stable hue for a chapter: it depends only on the book and the chapter number,
    so adding chapters never recolours the existing ones."""
    m = re.match(r"ch(\d+)", chapter)
    if not m:
        return None
    offset = zlib.crc32(book_dir_name.encode("utf-8")) % 360
    return (offset + GOLDEN_ANGLE * int(m.group(1))) % 360


def _books(vault_root: Path) -> list[tuple[str, list[str]]]:
    out = []
    for d in sorted((vault_root / "books").glob("*")):
        chapters = sorted(c.name for c in (d / "chapters").glob("*") if c.is_dir()) if d.is_dir() else []
        if chapters:
            out.append((d.name, chapters))
    return out


def build_groups(vault_root: Path, mode: str) -> list[dict]:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    groups = [_group("tag:#bridge", _from_hex(BRIDGE))]

    if mode == "types":
        for kind, tags in KINDS.items():
            groups += [_group(f"tag:#{tag}", _from_hex(TYPE_COLORS[kind])) for tag in tags]
        return groups

    for book, chapters in _books(vault_root):
        for chapter in chapters:
            where = f"path:books/{book}/chapters/{chapter}"
            hue = chapter_hue(book, chapter)
            for kind, tags in KINDS.items():
                s, l = TIERS[kind] if hue is not None else (GREY[0], TIERS[kind][1])
                groups += [_group(f"{where} tag:#{tag}", _rgb(hue or 0, s, l)) for tag in tags]
            s, l = TIERS["concept"] if hue is not None else (GREY[0], 0.62)
            groups.append(_group(where, _rgb(hue or 0, s, l)))   # anything else in the chapter
    return groups


# ---------------------------------------------------------------- merging into graph.json

def _config_path(vault_root: Path) -> Path:
    return vault_root / ".studyassistant" / "graph-colors.json"


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def sync_graph_colors(vault_root: Path, mode: str | None = None) -> dict:
    cfg = _read_json(_config_path(vault_root)) or {}
    mode = mode or cfg.get("mode") or "chapters"
    ours = build_groups(vault_root, mode)

    graph_file = vault_root / ".obsidian" / "graph.json"
    if graph_file.exists():
        graph = _read_json(graph_file)
        if graph is None:      # never overwrite a settings file we cannot read
            return {"mode": mode, "groups": len(ours), "written": False,
                    "reason": f"{graph_file} is not valid JSON, so it was left alone."}
    else:
        graph = {}

    previous = set(cfg.get("queries", []))
    mine = {g["query"] for g in ours}
    theirs = [g for g in graph.get("colorGroups", [])
              if isinstance(g, dict) and g.get("query") not in previous and g.get("query") not in mine]
    merged = {**graph, "colorGroups": [*theirs, *ours]}

    changed = merged != graph
    if changed:
        backup = graph_file.with_name("graph.json.before-leuko")
        if graph_file.exists() and not backup.exists():
            backup.write_text(graph_file.read_text(encoding="utf-8"), encoding="utf-8")
        _write_json(graph_file, merged)
    _write_json(_config_path(vault_root), {"mode": mode, "queries": [g["query"] for g in ours]})
    return {"mode": mode, "groups": len(ours), "written": changed, "file": str(graph_file),
            "kept_yours": len(theirs)}


def sync_quietly(vault_root: Path) -> None:
    """For the app itself: colours are a nicety, so a failure here must never break anything."""
    try:
        sync_graph_colors(vault_root)
    except Exception:
        pass


def legend(vault_root: Path, mode: str) -> list[str]:
    lines = []
    if mode == "types":
        names = {"chapter": "chapter page", "study": "summary / key concepts / common doubts",
                 "concept": "concept", "doubt": "doubt", "highlights": "highlights"}
        lines += [f"  {TYPE_COLORS[k]}  {names[k]}" for k in KINDS]
    else:
        for book, chapters in _books(vault_root):
            lines.append(f"  {book}")
            for chapter in chapters:
                hue = chapter_hue(book, chapter)
                swatch = "#%06x" % _rgb(hue or 0, *(TIERS["concept"] if hue is not None else (0, 0.62)))
                lines.append(f"    {swatch}  {chapter}")
    lines.append(f"  {BRIDGE}  bridge (a note that links two chapters)")
    return lines


def main(args: list[str]) -> None:
    from app.config import settings
    mode = args[args.index("--mode") + 1] if "--mode" in args else None
    report = sync_graph_colors(settings.vault_dir, mode)
    if not report.get("written") and "reason" in report:
        sys.exit(report["reason"])
    print(f'Mode "{report["mode"]}": {report["groups"]} colour groups '
          f'({"written to" if report["written"] else "already in"} {report["file"]}).')
    if report["kept_yours"]:
        print(f'Kept {report["kept_yours"]} colour groups you made yourself.')
    print("\n".join(legend(settings.vault_dir, report["mode"])))
    print("\nClose the graph view and open it again (or restart Obsidian) to see the colours.")


if __name__ == "__main__":
    main(sys.argv[1:])
