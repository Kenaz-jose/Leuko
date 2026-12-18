from __future__ import annotations

import json
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.index.vector_store import get_page_chunks
from app.llm.client import complete
from app.ingest.outline import headings_for_page, load_outline

PROMPT = (Path(__file__).resolve().parent.parent / "prompts" / "reader.txt").read_text(
    encoding="utf-8"
)
MAX_PAGE_CHARS = 6000      # keeps very long pages inside small models' context
RECENT_PAGES = 3           # how many recent page notes go into the prompt
MAX_TERMS = 40


@dataclass
class PageExplanation:
    pdf_page: int
    printed_page: str
    explanation: str
    summary: str          
    terms: list[str]
    unchecked_numbers: list[str] = field(default_factory=list)
    section: list[str] = field(default_factory=list)
    key_points: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _notes(state: dict) -> str:
    lines = [
        f"- pdf page {h['pdf_page']} (printed {h['printed_page']}): {h['summary']}"
        for h in state.get("history", [])[-RECENT_PAGES:]
    ]
    if state.get("terms"):
        lines.append("Terms met so far: " + "; ".join(state["terms"]))
    return "\n".join(lines) or "(nothing yet)"


def _parse(raw: str) -> tuple[str, str, list[str]]:
    m = re.search(r"EXPLANATION:\s*(.*?)\s*SUMMARY:\s*(.*?)\s*TERMS:\s*(.*)", raw, re.DOTALL)
    if not m:                                  # model ignored the format: keep the text, learn nothing
        return raw.strip(), "", []
    terms = [t.strip() for t in re.split(r"[;\n]", m.group(3)) if t.strip()][:6]
    return m.group(1).strip(), " ".join(m.group(2).split()[:60]), terms

_DECIMAL = re.compile(r"(?<![\d.])\d+\.\d+(?![\d.])")


def _unchecked_numbers(explanation: str, page_text: str) -> list[str]:
    """Decimal numbers in the explanation that never appear on the page."""
    on_page = set(_DECIMAL.findall(page_text))
    return sorted({n for n in _DECIMAL.findall(explanation) if n not in on_page})


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).lower())


def _key_points(block: str, page_text: str) -> list[dict]:
    """Lines of "point || quote". A quote that is not on the page is dropped."""
    page = _squash(page_text)
    points = []
    for line in block.splitlines():
        point, _, quote = line.strip().lstrip("-*•0123456789.) ").partition("||")
        point, quote = point.strip(), quote.strip().strip('"“”')
        if not point:
            continue
        found = len(_squash(quote)) >= 10 and _squash(quote) in page
        points.append({"point": point, "quote": quote if found else ""})
    return points[:5]


def explain_page(
    index_dir: Path, pdf_page: int, state: dict | None = None, headings: list[str] | None = None
) -> PageExplanation | None:
    
    chunks = get_page_chunks(index_dir, pdf_page)
    if not chunks:                             # blank, figure-only or scanned page
        return None
    page_text = " ".join(c["text"] for c in chunks)[:MAX_PAGE_CHARS]
    raw = complete(
        [
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": f"Location in the book: {' > '.join(headings or []) or 'unknown'}\n\n"
                f"Notes on recent pages:\n{_notes(state or {})}\n\n"
                f"Current page text (pdf page {pdf_page}):\n{page_text}",
            },
        ]
    )
    main, _, block = raw.partition("KEYPOINTS:")
    explanation, summary, terms = _parse(main)
    return PageExplanation(
        pdf_page, chunks[0]["printed_page"], explanation, summary, terms,
        _unchecked_numbers(explanation, page_text),
        headings or [],
        _key_points(block, page_text),
    )

def update_state(state: dict, result: PageExplanation) -> dict:
    # re-reading a page replaces its old note instead of duplicating it
    history = [h for h in state.get("history", []) if h["pdf_page"] != result.pdf_page]
    if result.summary:
        history.append(
            {"pdf_page": result.pdf_page, "printed_page": result.printed_page, "summary": result.summary}
        )
    terms = list(state.get("terms", []))
    known = {t.lower() for t in terms}
    for t in result.terms:
        if t.lower() not in known:
            known.add(t.lower())
            terms.append(t)
    return {"history": history, "terms": terms[-MAX_TERMS:]}


if __name__ == "__main__":
    # python -m app.agents.reader <index_dir> <pdf_page> [--fresh]
    index_dir, page = Path(sys.argv[1]), int(sys.argv[2])
    state_file = index_dir / "state.json"     # temporary: index/state.py replaces this in week 5
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if "--fresh" in sys.argv:
        state = {}

    outline = load_outline(index_dir)
    headings = headings_for_page(outline, page) if outline else []
    result = explain_page(index_dir, page, state, headings)
    if result is None:
        sys.exit(f"pdf page {page} has no extractable text.")
    state_file.write_text(json.dumps(update_state(state, result), indent=2, ensure_ascii=False))

    print(f"[pdf {result.pdf_page} / printed {result.printed_page}]\n")
    print(result.explanation)
    print(f"\n--- this page: {result.summary}")
    print(f"--- terms: {'; '.join(result.terms)}")
    if result.unchecked_numbers:
        print(f"⚠ numbers not found on the page: {', '.join(result.unchecked_numbers)}")