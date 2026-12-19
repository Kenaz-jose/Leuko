"""Writes a chapter's generated study notes into the vault as three Markdown notes:

  chapters/<chapter>/notes/<chapter>-summary.md
  chapters/<chapter>/notes/<chapter>-key-concepts.md
  chapters/<chapter>/notes/<chapter>-common-doubts.md

The notes are labelled as generated. If the student edits one in Obsidian, a later
regeneration writes <name>-new.md beside it and never touches the edited file.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from app.vault.chapters import add_to_hub, find_concept, link
from app.vault.schema import fm_lines

_HEADER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)


def _sha(body: str) -> str:
    return hashlib.sha1(body.strip().encode("utf-8")).hexdigest()


def _page(book_dir: Path, pdf_page: int, printed: str) -> str:
    label = printed or f"pdf {pdf_page}"
    return f"[[books/{book_dir.name}/source.pdf#page={pdf_page}|p. {label}]]"


def _write(path: Path, type_: str, chapter: str, result: dict, body: str) -> Path:
    sha = _sha(body)
    if path.exists():
        old = path.read_text(encoding="utf-8")
        m = _HEADER.match(old)
        stored = re.search(r'(?m)^body_sha:\s*"?([0-9a-f]+)"?', m.group(1)) if m else None
        if stored and stored.group(1) == _sha(old[m.end():]):
            if stored.group(1) == sha:
                return path                      # nothing changed
        else:
            path = path.with_name(path.stem.removesuffix("-new") + "-new.md")   # student edited it
    header = "\n".join([
        "---", f"type: {type_}", *fm_lines(type_, chapter), "generated: true",
        f'generated_at: "{result["generated_at"]}"', f"model: {json.dumps(result['model'])}",
        f'body_sha: "{sha}"', "---", ""])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(header + "\n" + body.strip() + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def _pages(s: dict) -> str:
    return s["printed_start"] if s["start"] == s["end"] else f'{s["printed_start"]}–{s["printed_end"]}'


def save_chapter_notes(book_dir: Path, result: dict, own_doubts: list[dict]) -> list[Path]:
    chapter, title = result["chapter"], result["title"]
    folder = book_dir / "chapters" / chapter / "notes"
    stems = {k: f"{chapter}-{k}" for k in ("summary", "key-concepts", "common-doubts")}

    def to(kind: str) -> str:                     # link to a sibling note
        return f"[[books/{book_dir.name}/chapters/{chapter}/notes/{stems[kind]}|{kind.replace('-', ' ')}]]"

    note = ("> Generated from the book. Check it against the pages, and edit freely: "
            "your edits are never overwritten.\n")

    # ---- summary
    lines = [f"# {title}: summary", "", note, result["summary"], "", "## Sections", ""]
    for s in result["sections"]:
        lines += [f'### {s["title"]} (p. {_pages(s)})', s["summary"], ""]
    lines += ["## Study next", f'- {to("key-concepts")}', f'- {to("common-doubts")}']

    # ---- key concepts
    kc = [f"# {title}: key concepts", "", note,
          "Make each one your own: write it in your words in its concept note.", ""]
    for c in result["concepts"]:
        mine = find_concept(book_dir, re.sub(r"[^a-z0-9]+", "-", c["term"].lower()).strip("-"))
        yours = link(book_dir, mine, "your note") if mine else "no note yet"
        kc.append(f'- **{c["term"]}** ({_page(book_dir, c["pdf_page"], c["printed_page"])}): '
                  f'{c["definition"]} ({yours})')
        kc.append(f'  > {c["quote"]}' if c["quote"] else "  > _No sentence in the book matched this definition. Check it on the page._")
    if not result["concepts"]:
        kc.append("_No concepts could be verified against the text._")
    kc += ["", "## Study next", f'- {to("summary")}', f'- {to("common-doubts")}']

    # ---- doubts
    db = [f"# {title}: common doubts", "", note,
          "## Likely doubts, answered from the text", ""]
    for d in result["doubts"]:
        db += [f'### {d["question"]}', f'{d["answer"]} ({_page(book_dir, d["pdf_page"], d["printed_page"])})',
               f'> {d["quote"]}', ""]
    if not result["doubts"]:
        db += ["_No doubts could be verified against the text._", ""]
    db += ["## Your doubts in this chapter", ""]
    for d in sorted(own_doubts, key=lambda x: (x.get("pdf_page") or 0, x["date"])):
        target = Path(d["path"])
        page = f' (p. {d["printed_page"] or d["pdf_page"]})' if d.get("pdf_page") else ""
        db.append(f'- {link(book_dir, target, d["question"][:80])}{page}')
    if not own_doubts:
        db.append("_You have not asked a doubt in this chapter yet._")
    db += ["", "## Study next", f'- {to("summary")}', f'- {to("key-concepts")}']

    written = []
    for kind, type_, body in (("summary", "summary", lines), ("key-concepts", "key-concepts", kc),
                              ("common-doubts", "common-doubts", db)):
        path = _write(folder / f"{stems[kind]}.md", type_, chapter, result, "\n".join(body))
        add_to_hub(book_dir, path, path.stem)
        written.append(path)

    sidecar = book_dir / ".index" / "chapter_notes" / chapter / "notes.json"
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({**result, "own_doubts": [
        {"question": d["question"], "pdf_page": d.get("pdf_page"), "printed_page": d.get("printed_page"),
         "note": d["note"]} for d in own_doubts]}, indent=1, ensure_ascii=False), encoding="utf-8")
    return written
