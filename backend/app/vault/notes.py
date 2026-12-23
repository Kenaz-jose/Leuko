from __future__ import annotations

import re 
import yaml
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.ids import slugify
from app.index.vector_store import get_page_chunks
from app.vault.books import read_meta
from app.vault.chapters import (add_to_hub, chapter_for, chapter_of, doubt_files,
                                find_concept, link)
from app.vault.concepts import record_doubt, resolve_concepts
from app.vault.repeat import find_same, rewrite
from app.vault.schema import fm_lines

def _yaml(value) -> str:
    # JSON strings, numbers, true/false and null are all valid YAML, and the
    # quoting keeps a question like: Why is "W1" zero? from breaking the header.
    return json.dumps(value, ensure_ascii=False)


def _oneline(text: str) -> str:
    return " ".join(text.split())


def _printed_page(book_dir: Path, pdf_page: int | None) -> str | None:
    if pdf_page is None:
        return None
    try:
        chunks = get_page_chunks(book_dir / ".index", pdf_page)
        return (chunks[0]["printed_page"] or None) if chunks else None
    except Exception:
        return None


def _create_without_overwriting(folder: Path, stem: str, text: str) -> Path:
    """Write the text to a temporary file, then give it its final name.
    os.link fails if the name is taken, so an existing note is never overwritten
    (a second question on the same page gets -2, -3 ...)."""
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{uuid.uuid4().hex}.tmp"
    tmp.write_text(text, encoding="utf-8")
    try:
        for n in range(1, 100):
            final = folder / (f"{stem}.md" if n == 1 else f"{stem}-{n}.md")
            try:
                os.link(tmp, final)
                return final
            except FileExistsError:
                continue
        raise OSError("Could not find a free note name.")
    finally:
        tmp.unlink(missing_ok=True)

_HEADER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", re.DOTALL)
_SOURCE = re.compile(
    r'^- (?:\[(\d+)\] )?\[\[[^\]]*?#page=(\d+)\|p\. ([^\]]*)\]\] \(([^)]*)\)(?: — "(.*)")?\s*$'
)


def _read_doubt(path: Path) -> dict | None:
    try:
        m = _HEADER.match(path.read_text(encoding="utf-8"))
        meta = yaml.safe_load(m.group(1)) if m else None
    except (OSError, yaml.YAMLError):
        return None                       # a note that is not valid is skipped, never a crash
    if not isinstance(meta, dict) or meta.get("type") != "doubt":
        return None

    body = re.sub(r"\A\s*# .*\n", "", m.group(2), count=1)   # drop the title line
    body = body.split("\nRelated:")[0]                        # links are not part of the answer
    guess = feedback = ""
    if body.lstrip().startswith("## My guess"):
        head, _, body = body.partition("\n## Answer\n")
        mine, _, coach = head.partition("\n## Feedback")
        guess, feedback = _unquote(mine), _unquote(coach)
    answer, _, tail = body.partition("\n## Sources")

    sources = []
    for line in tail.splitlines():
        s = _SOURCE.match(line.strip())
        if s:
            number, page, label, status, quote = s.groups()
            sources.append({
                "number": int(number) if number else len(sources) + 1,
                "pdf_page": int(page),
                "printed_page": "" if label.startswith("pdf ") else label,
                "verified": status == "verified",
                "quote": quote or "",
            })
    return {
        "id": str(meta.get("id", path.stem)),
        "note": path.name,
        "path": str(path),
        "question": str(meta.get("question", "")),
        "answer": answer.strip(),
        "guess": guess,
        "concepts": meta.get("concepts") or [],
        "feedback": feedback,
        "pdf_page": meta.get("pdf_page"),
        "printed_page": meta.get("printed_page"),
        "date": str(meta.get("date", "")),
        "covered": bool(meta.get("covered", True)),
        "verified": bool(meta.get("verified", False)),
        "sources": sources,
    }


def _quote(text: str) -> list[str]:
    # quoted lines can never be mistaken for the note's own headings
    return [f"> {line}" for line in text.strip().splitlines()]


def _unquote(block: str) -> str:
    return "\n".join(l[2:] for l in block.splitlines() if l.startswith("> "))


def _thinking(result: dict) -> list[str]:
    if not result.get("guess"):
        return []
    lines = ["## My guess", *_quote(result["guess"]), ""]
    if result.get("feedback"):
        lines += ["## Feedback", *_quote(result["feedback"]), ""]
    return lines + ["## Answer"]


def list_doubt_notes(book_dir: Path) -> list[dict]:
    notes = [n for p in doubt_files(book_dir) if (n := _read_doubt(p))]
    return sorted(notes, key=lambda n: n["date"])


def save_doubt_note(book_dir: Path, result: dict) -> Path:
    meta = read_meta(book_dir)
    page = result.get("current_pdf_page")
    question = _oneline(result["question"])
    when = datetime.now(timezone.utc).isoformat(timespec="seconds")
    suggested = resolve_concepts(book_dir, result.get("concepts", []))
    # link only to notes that exist: new ones are written by the student
    chapter = chapter_for(book_dir, page)
    concepts = [(p, t) for s, t in suggested if (p := find_concept(book_dir, s))]
    printed = _printed_page(book_dir, page)
    folder = book_dir / "chapters" / chapter / "doubts"
    same = find_same(folder, question, page)
    old = _read_doubt(same) if same else None
    if old:
        if old["covered"] and not result["covered"]:
            return same                     # never swap a real answer for "not covered"
        if not result.get("guess"):
            result = {**result, "guess": old["guess"], "feedback": old["feedback"]}

    lines = [
        "---",
        f"id: {_yaml(old['id'] if old else uuid.uuid4().hex[:8])}",
        "type: doubt",
        *fm_lines("doubt", chapter),
        f"book: {_yaml(meta['id'])}",
        f"book_title: {_yaml(meta['title'])}",
        f"pdf_page: {_yaml(page)}",
        f"printed_page: {_yaml(printed)}",
        f"date: {_yaml(when)}",
        f"covered: {_yaml(result['covered'])}",
        f"verified: {_yaml(result['verified'])}",
        f"uncited_sentences: {len(result.get('uncited_sentences', []))}",
        f"question: {_yaml(question)}",
        f"concepts: {_yaml([t for _, t in suggested])}",
        "---",
        "",
        f"# {question}",
        "",
        *_thinking(result),
        result["answer"],
    ]

    if result["sources"]:
        lines += ["", "## Sources"]
        for s in result["sources"]:
            label = s["printed_page"] or f"pdf {s['pdf_page']}"
            status = "verified" if s["verified"] else "not checked"
            # Obsidian opens the PDF at that page; the path starts at the vault folder
            link = f"[[books/{book_dir.name}/source.pdf#page={s['pdf_page']}|p. {label}]]"
            line = f"- {link} ({status})"
            if s.get("quote"):
                line += f' — "{_oneline(s["quote"])}"'
            lines.append(line)
    if concepts:
        links = " ".join(link(book_dir, p, t) if chapter_of(p) == chapter
                         else f"{t} ({chapter_of(p)})" for p, t in concepts)
        lines += ["", f"Related: {links}"]

    page_part = f"p{page:04d}" if page else "general"
    stem = f"{page_part}-{slugify(question)}"
    if same:
        path = same
        rewrite(path, "\n".join(lines) + "\n")
    else:
        path = _create_without_overwriting(folder, stem, "\n".join(lines) + "\n")
    label = f"p. {printed}" if printed else (f"pdf page {page}" if page else "no page")
    try:
        if not same:
            add_to_hub(book_dir, path, question.replace("[", "").replace("]", "").replace("|", " "))
        record_doubt(book_dir, path, [(p.stem, t) for p, t in concepts], question, label)
    except Exception:
        pass            # the doubt note is already saved; links are a bonus
    return path