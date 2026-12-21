"""Answer one question from every material in a collection, with citations that name the material."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from app.agents.doubt import (
    NOT_COVERED, PROMPT, _locate, _split_concepts, _split_evidence, _uncited_sentences,
)
from app.core.errors import StudyAssistantError
from app.ingest.embedder import embed_query
from app.llm.client import complete
from app.vault.collections import CollectionError, find_collection_dir, member_dirs

log = logging.getLogger(__name__)

PER_MATERIAL = 5      # most excerpts taken from one material
TOTAL = 10            # excerpts the model gets in all

RETRY = (
    "Rewrite your answer exactly in the required format: every sentence ends with its excerpt "
    'number like [2]; then a line "Evidence:" with one line per cited excerpt, written as '
    '[number] "one complete sentence copied exactly from that excerpt"; then a line "Concepts:". '
    "Add nothing else."
)


PLAN_PROMPT = (
    "Break the student's question into at most 3 short search phrases (3 to 8 words each) that "
    "name the distinct concepts or topics it asks about. For a question like 'How is X related to "
    "Y?' give one phrase for X and one for Y. Write one phrase per line and nothing else."
)


def _plan_queries(question: str) -> list[str]:
    """The question itself, plus one search per concept it mentions, so a question that joins two
    ideas finds the passages about each. If the planning call fails, the question alone is used."""
    try:
        raw = complete([{"role": "system", "content": PLAN_PROMPT}, {"role": "user", "content": question}])
    except StudyAssistantError:
        return [question]
    phrases = [re.sub(r'^[\s\-*\d.)"]+|["\s]+$', "", line) for line in raw.splitlines()]
    extra = [p for p in phrases if 3 <= len(p) <= 120 and p.casefold() != question.casefold()]
    return [question, *dict.fromkeys(extra)][:4]


def _locate_loose(quote: str, pool: list) -> set[int]:
    """Like _locate, but a quote the model shortened with "..." counts if every piece is
    copied word for word from the same excerpt."""
    parts = [p.strip() for p in re.split(r"\.\.\.|…", quote) if len(re.sub(r"\W+", "", p)) >= 10]
    if len(parts) <= 1:
        return _locate(parts[0] if parts else quote, pool)
    found = _locate(parts[0], pool)
    for part in parts[1:]:
        found &= _locate(part, pool)
    return found


def _select(per_material: list[list[dict]]) -> list[dict]:
    """Every material gets its best excerpts first, so one book cannot crowd out the others;
    the remaining places go to the closest excerpts overall."""
    by_dist = lambda h: h["_distance"]  # noqa: E731
    guaranteed = max(1, min(PER_MATERIAL, TOTAL // max(1, len(per_material))))
    chosen: list[dict] = []
    rest: list[dict] = []
    for hits in per_material:
        hits = sorted(hits, key=by_dist)
        chosen += hits[:guaranteed]
        rest += hits[guaranteed:]
    rest.sort(key=by_dist)
    chosen += rest[: max(0, TOTAL - len(chosen))]
    return sorted(chosen, key=by_dist)


def _search_index(index_dir: Path, vector: list[float], k: int) -> list[dict]:
    import lancedb          # imported here so the module loads without it in tests

    return lancedb.connect(str(index_dir)).open_table("chunks").search(vector).limit(k).to_list()


def _label(meta: dict, hit: dict) -> str:
    if meta.get("kind") == "video":
        return hit["printed_page"]                       # "12:34"
    return hit["printed_page"] or f"pdf {hit['pdf_page']}"


def _video_start(book_dir: Path, segment: int) -> float | None:
    try:
        t = json.loads((book_dir / "transcript.json").read_text(encoding="utf-8"))
        return float(t["segments"][segment - 1]["start"])
    except Exception:
        return None


def answer_collection_doubt(collection_id: str, question: str) -> dict:
    if find_collection_dir(collection_id) is None:
        raise CollectionError("That collection no longer exists.")
    members = [
        (d, m) for d, m in member_dirs(collection_id)
        if m.get("status") == "ready" and (d / ".index" / "chunks.lance").exists()
    ]
    if not members:
        raise CollectionError("This collection has no ready material to search yet.")

    queries = _plan_queries(question)
    vectors = [embed_query(q) for q in queries]          # each embedded once, searched in every material
    per_material: list[list[dict]] = []
    warnings: list[str] = []
    for d, meta in members:
        best: dict[str, dict] = {}
        try:
            for vector in vectors:
                for h in _search_index(d / ".index", vector, PER_MATERIAL):
                    if h["chunk_id"] not in best or h["_distance"] < best[h["chunk_id"]]["_distance"]:
                        best[h["chunk_id"]] = h
        except StudyAssistantError:
            raise
        except Exception as e:
            # one broken index must not block the others, but the student must hear about it
            log.exception("collection search failed for %s", meta.get("title"))
            warnings.append(f'Could not search "{meta.get("title")}" ({type(e).__name__}). Try "Reindex" on it.')
            continue
        per_material.append([{**h, "_dir": d, "_meta": meta} for h in best.values()])
    pool = [(h, False) for h in _select(per_material)]
    if not pool:
        return _not_covered(question, warnings)

    retrieved = [
        {"number": i, "book_title": h["_meta"]["title"], "label": _label(h["_meta"], h),
         "kind": "video" if h["_meta"].get("kind") == "video" else "pdf",
         "distance": round(float(h["_distance"]), 3), "preview": h["text"][:160]}
        for i, (h, _) in enumerate(pool, 1)
    ]
    context = "\n\n".join(
        f"[{i}] ({h['_meta']['title']}, "
        f"{'at ' if h['_meta'].get('kind') == 'video' else 'p. '}{_label(h['_meta'], h)}) {h['text']}"
        for i, (h, _) in enumerate(pool, 1)
    )
    messages = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": (
            "The excerpts come from several study materials on the same subject. "
            "The label in brackets names the material and the page or time. If the question joins ideas "
            "from different materials, say what each material says, citing each one. Only state a "
            "connection between them if an excerpt states it; otherwise say the excerpts do not link them.\n\n"
            f"Excerpts:\n{context}\n\nQuestion: {question}"
        )},
    ]
    answer = complete(messages).strip()

    if answer.startswith(NOT_COVERED):
        return _not_covered(question, warnings)

    if "Evidence:" not in answer:
        # smaller models often forget the quote lines; ask once for the right format
        try:
            again = complete([*messages, {"role": "assistant", "content": answer},
                              {"role": "user", "content": RETRY}]).strip()
            if "Evidence:" in again and not again.startswith(NOT_COVERED):
                answer = again
        except StudyAssistantError:
            pass

    answer, concepts = _split_concepts(answer)
    body, quotes = _split_evidence(answer)

    remap: dict[int, int] = {}
    verified: set[int] = set()
    quote_for: dict[int, str] = {}
    unmatched: list[str] = []
    for n, qs in quotes.items():
        found = set().union(*(_locate_loose(q, pool) for q in qs))
        if not found:
            unmatched += qs
            continue
        verified |= found
        if n not in found:
            remap[n] = min(found)
        for q in qs:
            for i in _locate_loose(q, pool):
                quote_for.setdefault(i, q)
    body = re.sub(r"\[(\d+)\]", lambda m: f"[{remap.get(int(m.group(1)), int(m.group(1)))}]", body)
    refs = {int(x) for x in re.findall(r"\[(\d+)\]", body)}
    cited = sorted(n for n in (refs or verified) if 1 <= n <= len(pool))

    sources = []
    for i in cited:
        h, _ = pool[i - 1]
        meta, d = h["_meta"], h["_dir"]
        video = meta.get("kind") == "video"
        start = _video_start(d, h["pdf_page"]) if video else None
        sources.append({
            "number": i,
            "book_id": meta["id"],
            "book_title": meta["title"],
            "kind": "video" if video else "pdf",
            "pdf_page": h["pdf_page"],               # segment number for a video
            "label": _label(meta, h),
            "start": start,
            "url": f"https://youtu.be/{meta['video_id']}?t={int(start)}" if video and start is not None and meta.get("video_id") else None,
            "text": h["text"],
            "quote": quote_for.get(i, ""),
            "verified": i in verified,
        })
    any_verified = any(s["verified"] for s in sources)
    reason = None if any_verified else ("no_evidence" if not quotes else "quote_not_found")
    return {
        "question": question, "answer": body, "covered": True, "sources": sources,
        "verified": any_verified, "reason": reason, "warnings": warnings,
        "retrieved": retrieved, "unmatched_quotes": unmatched, "queries": queries,
        "uncited_sentences": _uncited_sentences(body), "concepts": concepts, "note": None,
    }


def _not_covered(question: str, warnings: list[str] | None = None) -> dict:
    return {"question": question, "answer": NOT_COVERED, "covered": False, "sources": [],
            "verified": False, "reason": None, "warnings": warnings or [], "retrieved": [], "unmatched_quotes": [], "queries": [],
            "uncited_sentences": [], "concepts": [], "note": None}
