from __future__ import annotations

import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.index.vector_store import get_page_chunks, search
from app.llm.client import complete
from app.config import settings
from app.index.doubt_index import search_doubts

NOT_COVERED = "The retrieved pages do not cover this question."
PROMPT = (Path(__file__).resolve().parent.parent / "prompts" / "doubt.txt").read_text(
    encoding="utf-8"
)


@dataclass
class Source:
    number: int
    pdf_page: int
    printed_page: str
    text: str
    is_current_page: bool
    verified: bool
    quote: str = ""


@dataclass
class DoubtAnswer:
    question: str
    answer: str
    covered: bool
    current_pdf_page: int | None
    sources: list[Source]          # only the excerpts the answer actually cited
    verified: bool = False
    uncited_sentences: list[str] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)
    related_doubts: list[dict] = field(default_factory=list)
    def to_dict(self) -> dict:
        return asdict(self)


def _label(hit: dict) -> str:
    return hit["printed_page"] or f"pdf {hit['pdf_page']}"

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _split_evidence(answer: str) -> tuple[str, dict[int, list[str]]]:
    body, _, tail = answer.partition("Evidence:")
    quotes: dict[int, list[str]] = {}
    for line in tail.splitlines():
        m = re.match(r"""\s*\[(\d+)\]\s*["“'](.+?)["”']\s*$""", line)
        if m:
            quotes.setdefault(int(m.group(1)), []).append(m.group(2))
    # "**Evidence:**" leaves its opening asterisks behind
    body = re.sub(r"(?:\n[ \t]*[*#_]+[ \t]*)+$", "", body.strip())
    return body.strip(), quotes

def _squash(s: str) -> str:
    return re.sub(r"[\W_]+", "", s.lower())

def _contains(text: str, quote: str) -> bool:
    if _norm(quote) in _norm(text):
        return True
    # tolerant match: ignore spaces, punctuation and math symbols, which PDFs encode inconsistently
    q = _squash(quote)
    return len(q) >= 10 and q in _squash(text)

def _locate(quote: str, pool: list) -> set[int]:
    return {i for i, (h, _) in enumerate(pool, 1) if _norm(quote) and _contains(h["text"], quote)}

def _uncited_sentences(body: str) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", body.strip())
    return [s for s in sentences if len(s) > 25 and not re.search(r"\[\d+\]", s)]

def _split_concepts(answer: str) -> tuple[str, list[str]]:
    head, marker, tail = answer.rpartition("Concepts:")
    if not marker:                    # the model skipped the line: no concepts, nothing breaks
        return answer, []
    names = [n.strip(" -•*\"'`.") for n in re.split(r"[;\n]", tail)]
    return head.strip(), [n for n in names if n][:3]

def _remembered(index_dir: Path, question: str) -> list[dict]:
    """Earlier doubts from this book that are close enough to the new question."""
    try:
        hits = search_doubts(index_dir.parent, question)   # index_dir is <book>/.index
    except Exception:
        return []                    # memory is a bonus: a failure here never blocks an answer
    return [h for h in hits if h["_distance"] <= settings.past_doubt_max_distance]

_PROOF_END = re.compile(r"(?i:\bhence (the )?(result|proof)\b|\bq\.?e\.?d\b|\bproved\b|completes the proof)|[∎□■]")


def _nearby_pages(index_dir: Path, page: int, whole_proof: bool) -> list[tuple[int, list[dict]]]:
    """The current page, plus the neighbours it runs into, in reading order."""
    here = get_page_chunks(index_dir, page)
    text = " ".join(c["text"] for c in here).strip()
    pages = {page: here}
    starts_mid = bool(text) and text[0].islower()
    runs_on = bool(text) and not re.search(r"[.!?]['\")\]]*$", text)
    if page > 1 and (whole_proof or starts_mid):
        pages[page - 1] = get_page_chunks(index_dir, page - 1)
    if whole_proof or runs_on:
        pages[page + 1] = get_page_chunks(index_dir, page + 1)
    if whole_proof:
        after = " ".join(c["text"] for c in pages[page + 1])
        if after and not _PROOF_END.search(f"{text} {after}"):     # still going: one more page
            pages[page + 2] = get_page_chunks(index_dir, page + 2)
    return sorted(pages.items())


def _gather(index_dir: Path, question: str, current_pdf_page: int | None, k: int,
            whole_proof: bool = False):
    """The excerpts to answer from, and the similar earlier doubts."""
    pool: list[tuple[dict, bool]] = []
    seen: set[str] = set()

    # 1. the page the student is looking at, with the pages it spills over to
    if current_pdf_page is not None:
        for number, chunks in _nearby_pages(index_dir, current_pdf_page, whole_proof):
            for hit in chunks:
                seen.add(hit["chunk_id"])
                pool.append((hit, number == current_pdf_page))

    # 2. then the best matches from the rest of the book
    for hit in search(index_dir, question, k=k):
        if hit["chunk_id"] not in seen:
            seen.add(hit["chunk_id"])
            pool.append((hit, False))

    # 3. pages that supported earlier, similar doubts (their verified quotes, found again in the book)
    related = _remembered(index_dir, question)
    for past in related:
        for q in past["quotes"][:2]:
            for hit in get_page_chunks(index_dir, q["pdf_page"]):
                if hit["chunk_id"] not in seen and _contains(hit["text"], q["quote"]):
                    seen.add(hit["chunk_id"])
                    pool.append((hit, False))
    return pool, related


def answer_doubt(
    index_dir: Path,
    question: str,
    current_pdf_page: int | None = None,
    k: int = 5,
    asked: str = "",          # the question with its context, if it is a follow-up
) -> DoubtAnswer:
    pool, related = _gather(index_dir, asked or question, current_pdf_page, k)

    context = "\n\n".join(
        f"[{i}] (p. {_label(h)}{', current page' if cur else ''}) {h['text']}"
        for i, (h, cur) in enumerate(pool, 1)
    )
    answer = complete(
        [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": f"Excerpts:\n{context}\n\nQuestion: {asked or question}"},
        ]
    ).strip()

    if answer.startswith(NOT_COVERED):
        return DoubtAnswer(question, NOT_COVERED, False, current_pdf_page, [])

    answer, concepts = _split_concepts(answer)
    body, quotes = _split_evidence(answer)

    # The quote is the evidence, the number is just a label. Trust the quote.
    remap: dict[int, int] = {}
    verified_nums: set[int] = set()
    for n, qs in quotes.items():
        found = set().union(*(_locate(q, pool) for q in qs))
        if not found:
            continue                     # quote is not in any excerpt: stays unverified
        verified_nums |= found
        if n not in found:
            remap[n] = min(found)        # model named the wrong excerpt, fix the label

    quote_for: dict[int, str] = {}
    for qs in quotes.values():
        for q in qs:
            for i in _locate(q, pool):
                quote_for.setdefault(i, q)

    body = re.sub(
        r"\[(\d+)\]",
        lambda m: f"[{remap.get(int(m.group(1)), int(m.group(1)))}]",
        body,
    )
    body_refs = {int(x) for x in re.findall(r"\[(\d+)\]", body)}
    cited = sorted(n for n in (body_refs or verified_nums) if 1 <= n <= len(pool))

    sources = []
    for i in cited:
        hit, is_current = pool[i - 1]
        sources.append(
            Source(
                number=i,
                pdf_page=hit["pdf_page"],
                printed_page=hit["printed_page"],
                text=hit["text"],
                is_current_page=is_current,
                verified=i in verified_nums,
                quote=quote_for.get(i, ""),
            )
        )
    return DoubtAnswer(
        question, body, True, current_pdf_page, sources,
        verified=any(s.verified for s in sources),
        uncited_sentences=_uncited_sentences(body),
        concepts=concepts,
        related_doubts=[
            {"note": h["note"], "question": h["question"], "printed_page": h["printed_page"]}
            for h in related
        ],
    )


if __name__ == "__main__":
    # python -m app.agents.doubt <index_dir> "<question>" [current_pdf_page]
    page = int(sys.argv[3]) if len(sys.argv) > 3 else None
    result = answer_doubt(Path(sys.argv[1]), sys.argv[2], page)
    print(result.answer)
    if not result.covered:
        sys.exit(0)
    print("\nSources:")
    if not result.sources:
        print("  (the answer cited no excerpts, treat it with suspicion)")
    for s in result.sources:
        where = "current page" if s.is_current_page else "elsewhere in the book"
        mark = "✓ verified" if s.verified else "✗ NOT verified"
        print(f"  [{s.number}] p. {s.printed_page or 'pdf ' + str(s.pdf_page)} ({where}, {mark}): {s.text[:120]}...")
        if s.quote:
            print(f"      Evidence: {s.quote}")
    for r in result.related_doubts:
        print(f"\nYou asked something similar before: {r['question']} "
              f"(p. {r['printed_page'] or '?'}, note {r['note']})")