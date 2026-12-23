from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.agents.collection_doubt import answer_collection_doubt
from app.api.deps import get_book_dir
from app.vault.books import read_meta, with_shelf
from app.vault.ideas import explore, list_starting_points
from app.vault.concept_map import concept_map
from app.vault.explain import explain_link, give_link_feedback
from app.vault.bridges import accept_bridge, dismiss_bridge, find_bridges, undo_bridge, MIN_SCORE
from app.vault.collections import (
    create_collection, delete_collection, find_collection_dir, list_collections, member_dirs,
    read_collection, refresh_notes, rename_collection, save_collection_doubt, set_book_collection,
)

log = logging.getLogger(__name__)
router = APIRouter(tags=["collections"])


class NameBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class MoveBody(BaseModel):
    collection_id: str | None = None


class PairBody(BaseModel):
    a: str = Field(min_length=1, max_length=500)
    b: str = Field(min_length=1, max_length=500)


class ExploreBody(BaseModel):
    kind: str = Field(pattern="^(concept|doubt|text)$")
    ref: str = Field(min_length=1, max_length=1000)


class QuestionBody(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


def _get(collection_id: str) -> dict:
    cdir = find_collection_dir(collection_id)
    if cdir is None:
        raise HTTPException(404, "Collection not found.")
    return read_collection(cdir)


@router.get("/collections")
def get_collections():
    return list_collections()


@router.post("/collections", status_code=201)
def new_collection(body: NameBody):
    return create_collection(body.name)


@router.get("/collections/{collection_id}")
def get_collection(collection_id: str):
    c = _get(collection_id)
    return {**c, "members": [with_shelf(m) for _, m in member_dirs(collection_id)]}


@router.patch("/collections/{collection_id}")
def rename(collection_id: str, body: NameBody):
    _get(collection_id)
    return rename_collection(collection_id, body.name)


@router.delete("/collections/{collection_id}")
def remove(collection_id: str):
    _get(collection_id)
    delete_collection(collection_id)
    return {"ok": True}


@router.put("/books/{book_id}/collection")
def move_book(book_id: str, body: MoveBody):
    return with_shelf(set_book_collection(get_book_dir(book_id), body.collection_id))


@router.post("/collections/{collection_id}/notes")
def refresh(collection_id: str):
    _get(collection_id)
    return refresh_notes(collection_id)


@router.post("/collections/{collection_id}/doubts")
def ask(collection_id: str, body: QuestionBody):
    _get(collection_id)
    result = answer_collection_doubt(collection_id, body.question)
    result["notes_error"] = None
    try:
        refresh_notes(collection_id)         # material notes exist before the doubt links to them
        result["note"] = save_collection_doubt(collection_id, result) if result["covered"] else None
        refresh_notes(collection_id)         # so the hub lists the new question
    except Exception as e:
        # a failed save must never lose the answer, but the student must be told
        log.exception("could not write collection notes")
        result["notes_error"] = f"The answer could not be saved to Obsidian: {e}"
    return result


@router.get("/collections/{collection_id}/bridges")
def bridges(collection_id: str, min_score: float = Query(MIN_SCORE, ge=0.3, le=0.95)):
    _get(collection_id)
    return find_bridges(collection_id, min_score=min_score)


@router.post("/collections/{collection_id}/bridges/accept")
def bridge_accept(collection_id: str, body: PairBody):
    _get(collection_id)
    return accept_bridge(collection_id, body.a, body.b)


@router.post("/collections/{collection_id}/bridges/dismiss")
def bridge_dismiss(collection_id: str, body: PairBody):
    _get(collection_id)
    return dismiss_bridge(collection_id, body.a, body.b)


@router.post("/collections/{collection_id}/bridges/undo")
def bridge_undo(collection_id: str, body: PairBody):
    _get(collection_id)
    return undo_bridge(collection_id, body.a, body.b)


@router.get("/collections/{collection_id}/ideas")
def ideas(collection_id: str):
    _get(collection_id)
    return list_starting_points(collection_id)


@router.post("/collections/{collection_id}/explore")
def explore_connections(collection_id: str, body: ExploreBody):
    _get(collection_id)
    return explore(collection_id, body.kind, body.ref)


@router.get("/collections/{collection_id}/map")
def get_concept_map(collection_id: str, center: str = Query(min_length=1, max_length=500)):
    _get(collection_id)
    return concept_map(collection_id, center)


@router.post("/collections/{collection_id}/map/explain")
def explain_connection(collection_id: str, body: PairBody):
    _get(collection_id)
    return explain_link(collection_id, body.a, body.b)


class LinkAnswer(BaseModel):
    explanation: str = Field(max_length=6000)
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=2000)


@router.post("/collections/{collection_id}/map/feedback")
def connection_feedback(collection_id: str, body: LinkAnswer):
    _get(collection_id)
    return give_link_feedback(body.explanation, body.question, body.answer)
