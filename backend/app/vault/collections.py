"""Collections: a block of related study materials (PDFs and videos) on one subject.

Layout inside the vault:
  collections/<slug>-<id>/
    collection.json         name, id (the app reads this)
    <Name>.md               hub note for Obsidian: links every material and shared concept
    concepts/<concept> (<Name>).md   one note per concept that appears in 2+ materials
    doubts/*.md             questions asked across the whole collection

Membership is stored in each book's book.json ("collection_id"), so moving or renaming a
book folder never breaks it, and deleting a collection never touches a book.
Generated text lives between markers; anything the student writes outside them is kept.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

from app.vault.repeat import find_same, rewrite
from app.config import settings
from app.core.errors import StudyAssistantError
from app.core.ids import slugify
from app.vault.books import _book_dirs, read_meta, write_meta

BEGIN, END = "<!-- leuko:begin -->", "<!-- leuko:end -->"
BUSY = ("ingesting", "parsing", "ocr", "embedding")


class CollectionError(StudyAssistantError):
    """Shown to the student as is."""


# ---------------------------------------------------------------- storage

def collections_root() -> Path:
    root = Path(settings.vault_dir) / "collections"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _dirs() -> list[Path]:
    return [d for d in sorted(collections_root().iterdir()) if (d / "collection.json").exists()]


def read_collection(cdir: Path) -> dict:
    return json.loads((cdir / "collection.json").read_text(encoding="utf-8"))


def _write_collection(cdir: Path, data: dict) -> None:
    tmp = cdir / "collection.json.tmp"
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cdir / "collection.json")


def find_collection_dir(collection_id: str) -> Path | None:
    return next((d for d in _dirs() if read_collection(d).get("id") == collection_id), None)


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name or "").strip()
    if not 1 <= len(name) <= 60:
        raise CollectionError("A collection name needs 1 to 60 characters.")
    return name


def _check_unique(name: str, ignore_id: str | None = None) -> None:
    for d in _dirs():
        c = read_collection(d)
        if c["id"] != ignore_id and c["name"].casefold() == name.casefold():
            raise CollectionError(f'You already have a collection called "{c["name"]}".')


def create_collection(name: str) -> dict:
    name = _clean_name(name)
    _check_unique(name)
    cid = secrets.token_hex(3)
    cdir = collections_root() / f"{slugify(name)}-{cid}"
    cdir.mkdir(parents=True)
    data = {"id": cid, "name": name, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_collection(cdir, data)
    return data


def member_dirs(collection_id: str) -> list[tuple[Path, dict]]:
    out = []
    for d in _book_dirs():
        meta = read_meta(d)
        if meta.get("collection_id") == collection_id:
            out.append((d, meta))
    return out


def list_collections() -> list[dict]:
    counts: dict[str, int] = {}
    for d in _book_dirs():
        cid = read_meta(d).get("collection_id")
        if cid:
            counts[cid] = counts.get(cid, 0) + 1
    return [{**read_collection(d), "material_count": counts.get(read_collection(d)["id"], 0)} for d in _dirs()]


def rename_collection(collection_id: str, name: str) -> dict:
    cdir = find_collection_dir(collection_id)
    if cdir is None:
        raise CollectionError("That collection no longer exists.")
    name = _clean_name(name)
    _check_unique(name, ignore_id=collection_id)
    data = {**read_collection(cdir), "name": name}
    _write_collection(cdir, data)      # the folder keeps its old name: links in Obsidian stay valid
    return data


def delete_collection(collection_id: str) -> None:
    """Only the grouping goes. Materials, their notes and the collection's own notes stay."""
    cdir = find_collection_dir(collection_id)
    if cdir is None:
        raise CollectionError("That collection no longer exists.")
    members = member_dirs(collection_id)
    if any(m.get("status") in BUSY for _, m in members):
        raise CollectionError("Wait until every material in this collection has finished processing.")
    for d, meta in members:
        meta.pop("collection_id", None)
        write_meta(d, meta)
    (cdir / "collection.json").unlink()      # the folder with its notes stays in the vault


def set_book_collection(book_dir: Path, collection_id: str | None) -> dict:
    meta = read_meta(book_dir)
    if meta.get("status") in BUSY:
        # the ingest job rewrites book.json while it runs and would undo this change
        raise CollectionError("Wait until this material has finished processing.")
    if collection_id:
        if find_collection_dir(collection_id) is None:
            raise CollectionError("That collection no longer exists.")
        meta["collection_id"] = collection_id
    else:
        meta.pop("collection_id", None)
    write_meta(book_dir, meta)
    return meta


# ---------------------------------------------------------------- Obsidian notes

def _fname(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|#^\[\]]', "", text).strip() or "untitled"


def _link(path: Path, label: str, keep_suffix: bool = False) -> str:
    rel = path.relative_to(Path(settings.vault_dir))
    target = rel.as_posix() if keep_suffix else rel.with_suffix("").as_posix()
    return f"[[{target}|{label}]]"


def _write_generated(path: Path, head: str, block: str) -> None:
    """Create the note, or refresh only the part between the markers. A note the student has
    rewritten without markers is never touched."""
    block = f"{BEGIN}\n{block.rstrip()}\n{END}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{head}\n\n{block}\n", encoding="utf-8")
        return
    text = path.read_text(encoding="utf-8")
    if BEGIN in text and END in text:
        before, _, rest = text.partition(BEGIN)
        _, _, after = rest.partition(END)
        path.write_text(before + block + after, encoding="utf-8")


def _material_names(cdir: Path, members: list[tuple[Path, dict]]) -> dict[str, Path]:
    """book id -> its material note. Two materials with the same title get their id added."""
    titles = [_fname(m.get("title", d.name)) for d, m in members]
    out = {}
    for (d, m), t in zip(members, titles):
        name = f"{t} [{m['id']}]" if titles.count(t) > 1 else t
        out[m["id"]] = cdir / "materials" / f"{name}.md"
    return out


def _doubt_files(d: Path) -> list[Path]:
    return [f for f in d.rglob("*.md") if f.parent.name == "doubts" and ".index" not in f.parts]


def _write_material_note(note: Path, cname: str, hub: Path, d: Path, meta: dict) -> None:
    """The node that ties one book or video into the collection in Obsidian's graph:
    it links up to the collection and down to that material's own concept and doubt notes."""
    title = meta.get("title", d.name)
    kind = "video" if meta.get("kind") == "video" else "pdf"
    lines = [f"Part of {_link(hub, cname)}", ""]
    if kind == "video":
        lines.append(f"Source: [{title}]({meta.get('source_url', '')})")
    else:
        lines.append(f"Source: {_link(d / 'source.pdf', title, keep_suffix=True)}")
        if (d / "overview.md").exists():
            lines.append(f"Overview: {_link(d / 'overview.md', 'overview')}")
    concepts = sorted(_concept_files(d), key=lambda f: f.stem.lower())[:200]
    if concepts:
        lines += ["", "## Concept notes", *(f"- {_link(f, f.stem)}" for f in concepts)]
    doubts = sorted(_doubt_files(d), key=lambda f: f.stat().st_mtime, reverse=True)[:100]
    if doubts:
        lines += ["", "## Doubts", *(f"- {_link(f, f.stem)}" for f in doubts)]
    head = (f'---\ntype: collection-material\ncollection: "{cname}"\nkind: {kind}\n'
            f'book_id: {meta["id"]}\ngenerated_by: leuko\n---\n# {title}')
    _write_generated(note, head, "\n".join(lines))


def _material_line(note: Path, meta: dict) -> str:
    title = meta.get("title", note.stem)
    if meta.get("kind") == "video":
        mins = f" · {round(meta['duration'] / 60)} min" if meta.get("duration") else ""
        return f"- {_link(note, title)} · video{mins}"
    pages = f" · {meta['pdf_pages']} pages" if meta.get("pdf_pages") else ""
    return f"- {_link(note, title)} · PDF{pages}"


def _concept_files(d: Path) -> list[Path]:
    return [f for f in d.rglob("*.md") if f.parent.name == "concepts" and ".index" not in f.parts]


def _key(stem: str) -> str:
    return re.sub(r"[\s_-]+", " ", stem.lower()).strip()


def refresh_notes(collection_id: str) -> dict:
    cdir = find_collection_dir(collection_id)
    if cdir is None:
        raise CollectionError("That collection no longer exists.")
    name = read_collection(cdir)["name"]
    members = member_dirs(collection_id)

    # concepts that show up in two or more different materials
    found: dict[str, list[tuple[dict, Path]]] = {}
    for d, meta in members:
        for f in _concept_files(d):
            found.setdefault(_key(f.stem), []).append((meta, f))
    shared = {k: v for k, v in found.items() if len({m["id"] for m, _ in v}) >= 2}

    concept_links = []
    for _, occurrences in sorted(shared.items()):
        stems = [f.stem.replace("_", " ") for _, f in occurrences]
        title = next((x for x in stems if x[:1].isupper()), stems[0])      # "Entropy" over "entropy"
        note = cdir / "concepts" / f"{_fname(title)} ({_fname(name)}).md"
        lines = ["Appears in:"] + [
            f"- {_link(f, m.get('title', f.parent.name))}" for m, f in occurrences
        ]
        head = f'---\ntype: collection-concept\ncollection: "{name}"\ngenerated_by: leuko\n---\n# {title}'
        _write_generated(note, head, "\n".join(lines))
        concept_links.append(f"- [[{note.stem}]] · in {len({m['id'] for m, _ in occurrences})} materials")

    doubts = sorted((cdir / "doubts").glob("*.md"), reverse=True)[:15] if (cdir / "doubts").exists() else []
    hub = cdir / f"{_fname(name)}.md"
    notes = _material_names(cdir, members)
    for d, m in members:
        _write_material_note(notes[m["id"]], name, hub, d, m)
    material_lines = [_material_line(notes[m["id"]], m) for d, m in members] or ["_No materials yet._"]
    parts = ["## Materials", *material_lines]
    no_concepts = ["_None yet. They appear when two materials have a concept note with the same name._"]
    parts += ["", "## Shared concepts", *(concept_links or no_concepts)]
    if doubts:
        parts += ["", "## Questions across this collection", *(f"- [[{f.stem}]]" for f in doubts)]

    head = f'---\ntype: collection\ncollection: "{name}"\ngenerated_by: leuko\n---\n# {name}'
    _write_generated(hub, head, "\n".join(parts))
    return {"hub": hub.name, "materials": len(members), "shared_concepts": len(concept_links)}


def _concept_link(cdir: Path, members: list[tuple[Path, dict]], name: str) -> str:
    """Link a concept to the note that exists for it: the collection's shared note first,
    then any material's own concept note. Otherwise a plain link the student can fill in."""
    key = _key(name)
    shared = cdir / "concepts"
    if shared.exists():
        for f in shared.glob("*.md"):
            if _key(re.sub(r"\s*\(.*\)$", "", f.stem)) == key:
                return _link(f, name)
    for d, _ in members:
        for f in _concept_files(d):
            if _key(f.stem) == key:
                return _link(f, name)
    return f"[[{name}]]"


def save_collection_doubt(collection_id: str, result: dict) -> str:
    """One Markdown note per question asked across the collection.
    Returns its path inside the vault."""
    import hashlib

    cdir = find_collection_dir(collection_id)
    if cdir is None:
        raise CollectionError("That collection no longer exists.")
    name = read_collection(cdir)["name"]
    members = member_dirs(collection_id)
    notes = _material_names(cdir, members)
    hub = cdir / f"{_fname(name)}.md"
    now = datetime.now(timezone.utc)
    short = hashlib.sha1(f"{result['question']}{now.isoformat()}".encode()).hexdigest()[:4]
    path = cdir / "doubts" / f"{slugify(result['question'], 50)}-{short}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    same = find_same(path.parent, result["question"])
    path = same or path

    lines = [
        "---", "type: collection-doubt", f'collection: "{name}"', f"date: {now.date()}",
        f"verified: {str(result['verified']).lower()}", "---",
        f"# {result['question']}", "", f"Collection: {_link(hub, name)}", "", result["answer"], "",
    ]
    if result["sources"]:
        lines.append("## Sources")
        for s in result["sources"]:
            note = notes.get(s["book_id"])
            who = _link(note, s["book_title"]) if note else s["book_title"]
            where = f"at [{s['label']}]({s['url']})" if s.get("url") else (
                f"at {s['label']}" if s.get("kind") == "video" else f"p. {s['label']}")
            lines.append(f"{s['number']}. {who} {where} {'✓' if s['verified'] else '(not verified)'}")
            if s["quote"]:
                lines.append(f'   > "{s["quote"]}"')
    if result["concepts"]:
        lines += ["", "## Concepts", " ".join(_concept_link(cdir, members, c) for c in result["concepts"])]
    if same:
        rewrite(same, "\n".join(lines) + "\n")
    else:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path.relative_to(Path(settings.vault_dir)).as_posix()
