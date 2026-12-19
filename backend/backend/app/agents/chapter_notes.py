"""Chapter study notes: a summary, key concepts and likely doubts for one chapter.

A chapter is read in small pieces (a local 8B model cannot take a whole chapter at
once): every piece is summarised and mined for concepts and doubts, the pieces are
combined per section, and the sections are combined into the chapter summary.

Safeguards, in line with the rest of the app:
- a quote must be found on the page it is credited to, or it is dropped;
- a doubt without a verified quote is dropped (it would be ungrounded);
- a concept whose term is not in the text is dropped;
- every model call is cached, so a stopped or failed run resumes where it stopped.

python -m app.agents.chapter_notes <book-id> <chapter number or folder name> [--force]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from app.core.ids import slugify
from app.ingest.outline import OutlineEntry

PROMPT_VERSION = "1"
WINDOW_CHARS = int(os.environ.get("SA_CHAPTER_WINDOW", 3500))   # input per model call; lower is faster
OUTPUT_TOKENS = 600          # an answer longer than this is a model that has started to ramble
MAX_CONCEPTS = 12
MAX_DOUBTS = 8
PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
STOP = {"of", "to", "the", "a", "an", "and", "in", "for", "on", "by", "with"}
_PRACTICE = re.compile(r"^(additional |challenge |conceptual |review )?(problems|questions|exercises)$", re.I)

# (pdf page) -> (text, printed page label), or None for a blank / figure-only page
PageSource = Callable[[int], "tuple[str, str] | None"]
Complete = Callable[[list[dict]], str]
Progress = Callable[[int, int, str], None]


# ------------------------------------------------------------------ chapters and sections

@dataclass
class Section:
    title: str
    start: int            # first pdf page
    end: int              # last pdf page, inclusive


def list_chapters(entries: list[OutlineEntry], last_page: int) -> list[dict]:
    from app.vault.chapters import find_chapters
    out = []
    for start, end, name in find_chapters(entries):
        at_start = [e for e in entries if e.pdf_page == start]
        title = min(at_start, key=lambda e: e.level).title if at_start else name
        out.append({"name": name, "title": title, "start": start,
                    "end": (end - 1) if end else last_page})
    return out


def chapter_sections(entries: list[OutlineEntry], chapter: dict) -> list[Section]:
    start, end = chapter["start"], chapter["end"]
    at_start = [e for e in entries if e.pdf_page == start]
    level = min((e.level for e in at_start), default=1)
    kids = sorted((e for e in entries if e.level == level + 1 and start <= e.pdf_page <= end),
                  key=lambda e: e.pdf_page)
    picked: list[tuple[str, int]] = []
    for e in kids:                                   # two bookmarks on one page are one section
        if not picked or e.pdf_page > picked[-1][1]:
            picked.append((e.title, e.pdf_page))
    if not picked:                                   # no sub-headings: slices of 12 pages
        picked = [(f"Pages {p}–{min(p + 11, end)}", p) for p in range(start, end + 1, 12)]
    elif picked[0][1] > start:
        picked.insert(0, ("Introduction", start))
    sections = []
    for i, (title, first) in enumerate(picked):
        last = picked[i + 1][1] - 1 if i + 1 < len(picked) else end
        plain = re.sub(r"^\d+(\.\d+)*\s*", "", title).strip()
        if last >= first and not _PRACTICE.match(plain):    # skip problem sets
            sections.append(Section(title, first, last))
    return sections


# ------------------------------------------------------------------ windows

@dataclass
class Window:
    index: int
    section: int
    pages: list[int]
    text: str


def _pieces(text: str) -> list[str]:
    out = []
    while len(text) > WINDOW_CHARS:
        cut = text.rfind(" ", 0, WINDOW_CHARS)
        cut = cut if cut > WINDOW_CHARS // 2 else WINDOW_CHARS
        out.append(text[:cut])
        text = text[cut:].lstrip()
    return out + [text]


def make_windows(sections: list[Section], source: PageSource) -> tuple[list[Window], dict[int, str]]:
    windows: list[Window] = []
    printed: dict[int, str] = {}
    for si, sec in enumerate(sections):
        buf, pages = "", []

        def flush() -> None:
            nonlocal buf, pages
            if buf.strip():
                windows.append(Window(len(windows), si, pages, buf.strip()))
            buf, pages = "", []

        for page in range(sec.start, sec.end + 1):
            got = source(page)
            if not got or not got[0].strip():
                continue
            text, label = got
            printed[page] = label
            for piece in _pieces(" ".join(text.split())):
                block = f"[pdf page {page}]\n{piece}\n\n"
                if buf and len(buf) + len(block) > WINDOW_CHARS:
                    flush()
                buf += block
                pages = [*pages, page] if page not in pages else pages
        flush()
    return windows, printed


# ------------------------------------------------------------------ reading the model's answer

def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).lower())


def _tokens(text: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return frozenset(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOP)


def _lines(block: str) -> list[list[str]]:
    rows = []
    for line in block.splitlines():
        line = line.strip().lstrip("-*•0123456789.) ").strip()
        if line and line.lower().rstrip(".") != "none" and "||" in line:
            rows.append([c.strip().strip('"“”') for c in line.split("||")])
    return rows


def _find_page(quote: str, pages: dict[int, str]) -> int | None:
    q = _squash(quote)
    if len(q) < 15:
        return None
    return next((p for p, t in pages.items() if q in t), None)


def parse_part(raw: str, window: Window) -> dict:
    pages = {int(m.group(1)): _squash(body) for m in re.finditer(
        r"\[pdf page (\d+)\]\n(.*?)(?=\n\[pdf page \d+\]|\Z)", window.text, re.DOTALL)
        for body in [m.group(2)]}
    whole = _squash(window.text)
    m = re.search(r"SUMMARY:\s*(.*?)\s*CONCEPTS:\s*(.*?)\s*DOUBTS:\s*(.*)", raw, re.DOTALL)
    if not m:                                   # the model ignored the format: keep a summary only
        return {"summary": " ".join(raw.split()[:60]), "concepts": [], "doubts": []}
    concepts, doubts = [], []
    for row in _lines(m.group(2)):
        if len(row) < 2 or not (1 <= len(row[0].split()) <= 4) or _squash(row[0]) not in whole:
            continue                             # a term that is not in the text is not a concept
        quote = row[2] if len(row) > 2 else ""
        page = _find_page(quote, pages)
        concepts.append({"term": row[0], "definition": row[1], "quote": quote if page else "",
                         "pdf_page": page or next((p for p, t in pages.items() if _squash(row[0]) in t), window.pages[0]),
                         "verified": bool(page)})
    for row in _lines(m.group(3)):
        if len(row) < 3 or not row[0].endswith("?"):
            continue
        page = _find_page(row[2], pages)
        if page:                                 # ungrounded doubts are dropped, not shown
            doubts.append({"question": row[0], "answer": row[1], "quote": row[2], "pdf_page": page, "verified": True})
    return {"summary": " ".join(m.group(1).split()[:70]), "concepts": concepts, "doubts": doubts}


# ------------------------------------------------------------------ caching and model calls

def _cached(path: Path, key: str, make: Callable[[], dict]) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("key") == key:
                return data["value"]
        except (OSError, json.JSONDecodeError):
            pass
    value = make()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps({"key": key, "value": value}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return value


def _key(*parts: str) -> str:
    return hashlib.sha1("\x1f".join((PROMPT_VERSION, *parts)).encode("utf-8")).hexdigest()


def capped(ask: Callable[..., str], tokens: int = OUTPUT_TOKENS) -> Complete:
    return lambda messages: ask(messages, max_tokens=tokens)


def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


# ------------------------------------------------------------------ putting it together

def _ranked_concepts(parts: list[dict], windows: list[Window], sections: list[Section]) -> list[dict]:
    titles = [_tokens(s.title) for s in sections]
    groups: dict[frozenset, dict] = {}
    for part, w in zip(parts, windows):
        for c in part["concepts"]:
            g = groups.setdefault(_tokens(c["term"]), {"items": [], "windows": set()})
            g["items"].append(c)
            g["windows"].add(w.index)
    ranked = []
    for tokens, g in groups.items():
        if not tokens:
            continue
        best = sorted(g["items"], key=lambda c: (not c["verified"], c["pdf_page"]))[0]
        verified = sum(1 for c in g["items"] if c["verified"])
        score = 2 * verified + len(g["windows"]) + (3 if any(tokens <= t for t in titles) else 0)
        ranked.append((score, best))
    ranked.sort(key=lambda x: (-x[0], x[1]["pdf_page"]))
    return [c for _, c in ranked[:MAX_CONCEPTS]]


def _spread_doubts(parts: list[dict], windows: list[Window]) -> list[dict]:
    by_section: dict[int, list[dict]] = {}
    seen: list[frozenset] = []
    for part, w in zip(parts, windows):
        for d in part["doubts"]:
            t = _tokens(d["question"])
            if any(len(t & s) / max(len(t | s), 1) >= 0.6 for s in seen):
                continue                          # the same question twice
            seen.append(t)
            by_section.setdefault(w.section, []).append(d)
    out: list[dict] = []
    while len(out) < MAX_DOUBTS and any(by_section.values()):
        for si in sorted(by_section):             # one from each section in turn
            if by_section[si] and len(out) < MAX_DOUBTS:
                out.append(by_section[si].pop(0))
    return out


def build_chapter_notes(
    index_dir: Path, chapter: dict, entries: list[OutlineEntry], source: PageSource,
    model: str, ask: Complete, progress: Progress | None = None, force: bool = False,
) -> dict:
    cache = index_dir / "chapter_notes" / chapter["name"]
    if force and cache.exists():
        for f in cache.glob("*.json"):
            f.unlink()
    sections = chapter_sections(entries, chapter)
    windows, printed = make_windows(sections, source)
    if not windows:
        raise ValueError("This chapter has no extractable text (scanned pages need OCR first).")

    multi = [i for i in range(len(sections)) if sum(w.section == i for w in windows) > 1]
    total, done = len(windows) + len(multi) + 1, 0

    def tick(label: str) -> None:
        nonlocal done
        done += 1
        if progress:
            progress(done, total, label)

    part_prompt = _prompt("chapter_part.txt")
    parts = []
    for w in windows:
        def run(w=w) -> dict:
            raw = ask([{"role": "system", "content": part_prompt},
                       {"role": "user", "content": f"Chapter: {chapter['title']}\n"
                        f"Section: {sections[w.section].title}\n\nText:\n{w.text}"}])
            return parse_part(raw, w)
        parts.append(_cached(cache / f"w{w.index:04d}.json", _key(model, part_prompt, w.text), run))
        tick(f"{sections[w.section].title} ({done + 1} of {total})")

    summary_prompt = _prompt("chapter_summary.txt")

    def combine(label: str, items: list[str], words: int, name: str) -> str:
        body = "\n".join(items)

        def run() -> dict:
            return {"text": " ".join(ask([
                {"role": "system", "content": summary_prompt},
                {"role": "user", "content": f"Write at most {words} words about {label}.\n\nSummaries:\n{body}"},
            ]).split())}
        return _cached(cache / name, _key(model, summary_prompt, label, str(words), body), run)["text"]

    out_sections = []
    for si, sec in enumerate(sections):
        idx = [w.index for w in windows if w.section == si]
        if not idx:
            continue
        if len(idx) == 1:
            text = parts[idx[0]]["summary"]
        else:
            items = [f"(pdf pages {windows[i].pages[0]}–{windows[i].pages[-1]}) {parts[i]['summary']}" for i in idx]
            text = combine(f'the section "{sec.title}"', items, 90, f"s{si:03d}.json")
            tick(f"Combining {sec.title}")
        out_sections.append({"title": sec.title, "start": sec.start, "end": sec.end, "summary": text})

    overall = combine(f'the chapter "{chapter["title"]}"',
                      [f'({s["title"]}) {s["summary"]}' for s in out_sections], 150, "chapter.json")
    tick("Chapter summary")

    def label(p: int) -> str:
        return printed.get(p) or f"pdf {p}"

    concepts = [{**c, "printed_page": label(c["pdf_page"])} for c in _ranked_concepts(parts, windows, sections)]
    doubts = [{**d, "printed_page": label(d["pdf_page"])} for d in _spread_doubts(parts, windows)]
    for s in out_sections:
        s["printed_start"], s["printed_end"] = label(s["start"]), label(s["end"])
    return {
        "chapter": chapter["name"], "title": chapter["title"], "start": chapter["start"], "end": chapter["end"],
        "model": model, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": overall, "sections": out_sections, "concepts": concepts, "doubts": doubts,
    }


# ------------------------------------------------------------------ real sources and the command line

def index_source(index_dir: Path) -> PageSource:
    from app.index.vector_store import get_page_chunks

    def source(page: int):
        chunks = get_page_chunks(index_dir, page)
        if not chunks:
            return None
        return " ".join(c["text"] for c in chunks), chunks[0]["printed_page"] or ""
    return source


def last_page_of(book_dir: Path, entries: list[OutlineEntry]) -> int:
    import pymupdf
    try:
        return pymupdf.open(book_dir / "source.pdf").page_count
    except Exception:
        return max((e.pdf_page for e in entries), default=1)


def main(args: list[str]) -> None:
    from app.config import settings
    from app.ingest.outline import load_outline
    from app.llm.client import complete
    from app.vault.books import find_book_dir
    from app.vault.chapter_notes import save_chapter_notes
    from app.vault.notes import list_doubt_notes

    force = "--force" in args
    args = [a for a in args if a != "--force"]
    if len(args) != 2:
        sys.exit(__doc__)
    book_dir = find_book_dir(args[0])
    outline = load_outline(book_dir / ".index") if book_dir else None
    if not outline:
        sys.exit("Book not found, or it has no outline yet.")
    chapters = list_chapters(outline.entries, last_page_of(book_dir, outline.entries))
    want = args[1].lower()
    prefix = f"ch{int(want):02d}-" if want.isdigit() else None
    chapter = next((c for c in chapters if c["name"] == want or (prefix and c["name"].startswith(prefix))), None)
    if not chapter:
        sys.exit("Chapters: " + ", ".join(c["name"] for c in chapters))

    index_dir = book_dir / ".index"
    result = build_chapter_notes(
        index_dir, chapter, outline.entries, index_source(index_dir), settings.chat_model, capped(complete),
        progress=lambda d, t, label: print(f"[{d}/{t}] {label}", flush=True), force=force)
    own = [d for d in list_doubt_notes(book_dir) if Path(d["path"]).parent.parent.name == chapter["name"]]
    for p in save_chapter_notes(book_dir, result, own):
        print("wrote", p.relative_to(book_dir))


if __name__ == "__main__":
    main(sys.argv[1:])
