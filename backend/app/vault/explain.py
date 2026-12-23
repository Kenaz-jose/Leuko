"""Why two ideas on the concept map connect, in words, from the notes and the closest passages."""
from __future__ import annotations

import hashlib
import json

from app.config import settings
from app.ingest.embedder import embed_query
from app.llm.client import complete
from app.vault.bridges import BridgeError, _body, _state_dir, concept_items
from app.vault.ideas import _passages, doubt_items

PROMPT = """You help a student see how two ideas connect. Answer in under 200 words:
1. The connection, in two or three plain sentences.
2. The key equation or step that joins them, with math between $ signs.
State the conditions under which the equation holds.
3. A last line starting with "QUESTION:" that puts the connection to work in a new situation: a "what if"
or a prediction. It must not be answerable by repeating parts 1 or 2. Do not answer it.
Use the excerpts where they apply and name the material. Start any statement that comes from your own
knowledge rather than the excerpts with "General knowledge:". If the two ideas are not really connected,
say so plainly, invent no link and leave out the question."""

FEEDBACK = """A student answered a thinking question. In under 120 words say what is right, then what is
wrong or missing, then give one hint. Do not write out the full answer. Put math between $ signs.
If you are unsure whether something is right, say so."""


def give_link_feedback(explanation: str, question: str, answer: str) -> dict:
    return {"feedback": complete([
        {"role": "system", "content": FEEDBACK},
        {"role": "user", "content": f"Background:\n{explanation}\n\nQuestion: {question}\n\nStudent's answer: {answer}"},
    ], timeout=300).strip()}

def explain_link(collection_id: str, a_id: str, b_id: str, refresh: bool = False) -> dict:
    by_id = {i.id: i for i in concept_items(collection_id) + doubt_items(collection_id)}
    if a_id not in by_id or b_id not in by_id:
        raise BridgeError("One of those notes is no longer in this collection.")
    a, b = by_id[a_id], by_id[b_id]
    notes = [_body(i.path.read_text(encoding="utf-8"))[:700] for i in (a, b)]
    key = hashlib.sha1(json.dumps([PROMPT, settings.chat_model, sorted([a.name + notes[0], b.name + notes[1]])]).encode()).hexdigest()
    cache = _state_dir(collection_id) / f"link-{key}.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text(encoding="utf-8"))

    passages, _ = _passages(collection_id, embed_query(f"How is {a.name} related to {b.name}?"))
    excerpts = "\n\n".join(f"[{p['book_title']}, {p['label']}] {p['text']}" for p in passages[:5])
    text = complete([
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": f"Idea A: {a.name}\nNote: {notes[0]}\n\nIdea B: {b.name}\nNote: {notes[1]}"
                                    f"\n\nExcerpts:\n{excerpts}"},
    ], timeout=300).strip()
    body, _, question = text.rpartition("QUESTION:")
    if not body:                                  # the model left out the question
        body, question = text, ""
    out = {"explanation": body.strip().rstrip("*# ").strip(), "question": question.strip().lstrip("* ")}
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
