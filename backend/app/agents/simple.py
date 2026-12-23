"""Explains in plain words, and looks on the web when the book is not enough."""
from __future__ import annotations

import re
from pathlib import Path

from app.agents.doubt import (NOT_COVERED, DoubtAnswer, Source, _gather, _label, _locate,
                              _split_concepts, _split_evidence, answer_doubt)
from app.agents.router import Route, route
from app.config import settings
from app.llm.client import complete
from app.web.wikipedia import lookup

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
STYLES = {name: (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")
          for name in ("simple", "proof")}

# keep in step with SIMPLE in the frontend's ChatPanel.tsx
_SIMPLE = re.compile(
    r"\b(simpler|simply|simplify|simplified|(easy|simple|plain|layman'?s?) (words?|terms?|way|english|language)"
    r"|easier|(don'?t|do not|didn'?t|did not|can'?t|cannot|not able to) (quite )?(understand|get (it|this|that))"
    r"|confus(ed|ing)|eli5)\b",
    re.IGNORECASE,
)

def is_simple_request(question: str) -> bool:
    return bool(_SIMPLE.search(question))


def _context(pool: list) -> str:
    return "\n\n".join(
        f"[{i}] (p. {_label(h)}{', current page' if cur else ''}) {h['text']}"
        for i, (h, cur) in enumerate(pool, 1)
    )


def _explain(question: str, asked: str, page: int | None, pool: list, related: list,
             plan: Route) -> DoubtAnswer:
    """A simple or step-by-step explanation, with Wikipedia if the book is too thin."""
    web = []
    if settings.web_lookup and not plan.enough and plan.topic:
        web = lookup(plan.topic)               # only this short topic leaves your machine
    web_context = "".join(f"\n\n[W{i}] (web: {w['title']}) {w['text']}" for i, w in enumerate(web, 1))
    focus = f"\nAnswer only about: {plan.topic}. A page may hold other topics." if plan.topic else ""
    answer = complete([
        {"role": "system", "content": STYLES["proof" if plan.kind == "proof" else "simple"]},
        {"role": "user",
         "content": f"Excerpts:\n{_context(pool)}{web_context}\n\nQuestion: {asked}{focus}"},
    ]).strip()
    if NOT_COVERED in answer[:200]:
        return DoubtAnswer(question, NOT_COVERED, False, page, [])

    answer, concepts = _split_concepts(answer)
    body, quotes = _split_evidence(answer)

    # trust the quote, not the number: find which excerpt really holds it
    quote_for: dict[int, str] = {}
    for qs in quotes.values():
        for q in qs:
            for i in _locate(q, pool):
                quote_for.setdefault(i, q)
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", body)} | set(quote_for)
    sources = [
        Source(number=i, pdf_page=pool[i - 1][0]["pdf_page"],
               printed_page=pool[i - 1][0]["printed_page"], text=pool[i - 1][0]["text"],
               is_current_page=pool[i - 1][1], verified=i in quote_for, quote=quote_for.get(i, ""))
        for i in sorted(cited) if 1 <= i <= len(pool)
    ]
    # part of the answer text, so the links are also saved in the Obsidian note
    used = [(i, w) for i, w in enumerate(web, 1) if f"[W{i}]" in body]
    if used:
        links = "\n".join(f"- W{i}: [{w['title']}]({w['url']})" for i, w in used)
        body += f"\n\n**From the web (not from your book):**\n\n{links}"
    return DoubtAnswer(
        question, body, True, page, sources,
        verified=any(s.verified for s in sources),
        concepts=concepts,
        related_doubts=[{"note": h["note"], "question": h["question"],
                         "printed_page": h["printed_page"]} for h in related],
    )


def answer_question(index_dir: Path, question: str, page: int | None,
                    previous: str = "") -> DoubtAnswer:
    pool, related = _gather(index_dir, question, page, k=4)
    plan = route(question, previous, _context(pool), is_simple_request(question))
    asked = question
    if plan.followup:                          # "explain it again" needs to know what "it" is
        asked = f"{previous}\nFollow-up: {question}"
        pool, related = _gather(index_dir, asked, page, k=4)

    if plan.kind == "proof":                   # a proof rarely stops at the page edge
        pool, related = _gather(index_dir, asked, page, k=4, whole_proof=True)

    if plan.kind == "direct":
        result = answer_doubt(index_dir, question, page, asked=asked)
        if result.covered or not settings.web_lookup:
            return result
        plan.kind, plan.enough = "simple", False       # the book has nothing: try the web
        plan.topic = plan.topic or question
    return _explain(question, asked, page, pool, related, plan)
