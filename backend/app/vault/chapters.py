"""Which chapter a page belongs to, and where that chapter's notes live."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from app.core.ids import slugify
from app.ingest.outline import OutlineEntry, load_outline
from app.vault.graph_colors import sync_quietly
from app.vault.schema import fm_lines

GENERAL = "general"


def find_chapters(entries: list[OutlineEntry]) -> list[tuple[int, int | None, str]]:
    """(first page, page where it ends or None, folder name) for every chapter."""
    picked: list[tuple[OutlineEntry, int]] = []
    for pattern in (r"chapter\s+(\d+)", r"(\d+)(?![.\d])"):
        found = [(e, int(m.group(1))) for e in entries
                 if (m := re.match(pattern, e.title, re.IGNORECASE))]
        if found:
            top = min(e.level for e, _ in found)       # skips "Chapter 1" under Solutions
            picked = [(e, n) for e, n in found if e.level == top]
            if len(picked) >= 2:
                break
    if len(picked) < 2:                                # unnumbered book
        level = 1
        if any(e.level == 1 and re.match(r"(part|unit)\b", e.title, re.I) for e in entries):
            level = 2
        picked = [(e, n) for n, e in enumerate((e for e in entries if e.level == level), 1)]

    out = []
    for e, number in picked:
        end = next((x.pdf_page for x in entries
                    if x.level <= e.level and x.pdf_page > e.pdf_page), None)
        title = re.sub(r"^(chapter\s+)?\d+[.:]?\s*", "", e.title, flags=re.I) or e.title
        out.append((e.pdf_page, end, f"ch{number:02d}-{slugify(title)[:40].strip('-')}"))
    return out


def chapter_for(book_dir: Path, pdf_page: int | None) -> str:
    outline = load_outline(book_dir / ".index")
    if outline and pdf_page:
        for start, end, name in find_chapters(outline.entries):
            if start <= pdf_page and (end is None or pdf_page < end):
                return name
    return GENERAL


def doubt_files(book_dir: Path) -> list[Path]:
    return sorted([*book_dir.glob("chapters/*/doubts/*.md"), *book_dir.glob("doubts/*.md")])


def concept_files(book_dir: Path) -> list[Path]:
    return sorted([*book_dir.glob("chapters/*/concepts/*.md"), *book_dir.glob("concepts/*.md")])


def find_concept(book_dir: Path, slug: str) -> Path | None:
    """One note per concept in the whole book; "dielectrics" reuses "dielectric"."""
    files = concept_files(book_dir)
    notes = {p.stem: p for p in files}
    candidates = (slug, slug + "s", slug[:-1] if slug.endswith("s") else slug)
    for candidate in candidates:
        if candidate in notes:
            return notes[candidate]
    # a merged duplicate lives on as an alias of the note that absorbed it
    for p in files:
        names = _alias_slugs(p)
        if any(c in names for c in candidates):
            return p
    return None


def _alias_slugs(path: Path) -> list[str]:
    try:
        m = re.match(r"\A---\r?\n(.*?)\r?\n---", path.read_text(encoding="utf-8"), re.DOTALL)
        aliases = (yaml.safe_load(m.group(1)) or {}).get("aliases") if m else None
    except (OSError, yaml.YAMLError, AttributeError):
        return []
    return [slugify(str(a)) for a in aliases] if isinstance(aliases, list) else []


def chapter_of(note: Path) -> str:
    return note.parent.parent.name


def link(book_dir: Path, note: Path, label: str) -> str:
    return f"[[books/{book_dir.name}/{note.relative_to(book_dir).with_suffix('').as_posix()}|{label}]]"


def add_to_hub(book_dir: Path, note: Path, label: str) -> None:
    """The chapter's hub note links its own notes, which draws the cluster in Obsidian."""
    name = chapter_of(note)
    hub = book_dir / "chapters" / name / f"{name}.md"
    header = "\n".join(fm_lines("chapter", name))
    new_chapter = not hub.exists()
    text = hub.read_text(encoding="utf-8") if hub.exists() else f"---\ntype: chapter\n{header}\n---\n\n# {name}\n\n"
    line = f"- {link(book_dir, note, label)}"
    if f"/{note.parent.name}/{note.stem}|" not in text:
        hub.write_text(text + line + "\n", encoding="utf-8")
    if new_chapter:                                   # a new chapter gets its graph colour
        sync_quietly(book_dir.parent.parent)
