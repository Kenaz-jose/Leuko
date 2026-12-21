import json

import pytest

from app.config import settings
from app.vault import collections as C
from app.vault.books import read_meta, write_meta


@pytest.fixture()
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "vault_dir", tmp_path)
    return tmp_path


def make_book(vault, slug, bid, title, **extra):
    d = vault / "books" / f"{slug}-{bid}"
    d.mkdir(parents=True)
    write_meta(d, {"id": bid, "title": title, "status": "ready", "file_hash": bid * 8, **extra})
    return d


def test_create_rename_unique(vault):
    c = C.create_collection("  Physics  ")
    assert c["name"] == "Physics"
    with pytest.raises(C.CollectionError):
        C.create_collection("physics")                      # same name, any case
    with pytest.raises(C.CollectionError):
        C.create_collection("   ")
    assert C.rename_collection(c["id"], "Physics 2")["name"] == "Physics 2"
    assert C.list_collections()[0]["material_count"] == 0


def test_membership_and_delete_keep_materials(vault):
    c = C.create_collection("Physics")
    b = make_book(vault, "vol2", "aaaaaa", "University Physics Vol 2")
    C.set_book_collection(b, c["id"])
    assert read_meta(b)["collection_id"] == c["id"]
    assert C.list_collections()[0]["material_count"] == 1
    C.delete_collection(c["id"])
    assert "collection_id" not in read_meta(b) and b.exists()
    assert C.list_collections() == []


def test_busy_material_cannot_move(vault):
    c = C.create_collection("Physics")
    b = make_book(vault, "v", "bbbbbb", "Busy")
    meta = read_meta(b); meta["status"] = "embedding"; write_meta(b, meta)
    with pytest.raises(C.CollectionError):
        C.set_book_collection(b, c["id"])


def test_hub_and_shared_concepts(vault):
    c = C.create_collection("Physics")
    v2 = make_book(vault, "vol2", "aaaaaa", "Vol 2", collection_id=c["id"], pdf_pages=500)
    v3 = make_book(vault, "vol3", "cccccc", "Vol 3", collection_id=c["id"])
    lec = make_book(vault, "lec", "dddddd", "Entropy lecture", collection_id=c["id"], kind="video",
                    source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ", duration=1800)
    (v2 / "chapters" / "ch1" / "concepts").mkdir(parents=True)
    (v2 / "chapters" / "ch1" / "concepts" / "Entropy.md").write_text("mine")
    (v2 / "chapters" / "ch1" / "concepts" / "Heat.md").write_text("mine")
    (v3 / "concepts").mkdir()
    (v3 / "concepts" / "entropy.md").write_text("mine")
    (lec / "concepts").mkdir()
    (lec / "concepts" / "entropy.md").write_text("mine")

    out = C.refresh_notes(c["id"])
    assert out == {"hub": "Physics.md", "materials": 3, "shared_concepts": 1}      # Heat is in one material only

    cdir = C.find_collection_dir(c["id"])
    hub = (cdir / "Physics.md").read_text()
    assert f"[[collections/{cdir.name}/materials/Entropy lecture|Entropy lecture]] · video · 30 min" in hub
    assert f"[[collections/{cdir.name}/materials/Vol 2|Vol 2]] · PDF · 500 pages" in hub
    # each material has its own node, tied up to the collection and down to its own notes
    m2 = (cdir / "materials" / "Vol 2.md").read_text()
    assert f"Part of [[collections/{cdir.name}/Physics|Physics]]" in m2
    assert "[[books/vol2-aaaaaa/chapters/ch1/concepts/Entropy|Entropy]]" in m2
    assert "Source: [Entropy lecture](https://www.youtube.com/watch?v=dQw4w9WgXcQ)" in (cdir / "materials" / "Entropy lecture.md").read_text()
    assert "[[Entropy (Physics)]] · in 3 materials" in hub

    note = (cdir / "concepts" / "Entropy (Physics).md").read_text()
    assert "[[books/vol2-aaaaaa/chapters/ch1/concepts/Entropy|Vol 2]]" in note
    assert "[[books/vol3-cccccc/concepts/entropy|Vol 3]]" in note


def test_student_text_outside_markers_survives_refresh(vault):
    c = C.create_collection("Physics")
    C.refresh_notes(c["id"])
    hub = C.find_collection_dir(c["id"]) / "Physics.md"
    hub.write_text(hub.read_text() + "\nMY OWN THOUGHTS\n")
    make_book(vault, "v", "eeeeee", "New one", collection_id=c["id"])
    C.refresh_notes(c["id"])
    text = hub.read_text()
    assert "MY OWN THOUGHTS" in text and "New one" in text


def test_rewritten_note_without_markers_is_left_alone(vault):
    c = C.create_collection("Physics")
    hub = C.find_collection_dir(c["id"]) / "Physics.md"
    hub.write_text("completely mine")
    C.refresh_notes(c["id"])
    assert hub.read_text() == "completely mine"


def test_cross_material_answer_names_each_material(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = C.create_collection("Physics")
    for slug, bid, title, kind in [("vol2", "aaaaaa", "Vol 2", None), ("lec", "dddddd", "Lecture", "video")]:
        d = make_book(vault, slug, bid, title, collection_id=c["id"],
                      **({"kind": "video", "video_id": "dQw4w9WgXcQ"} if kind else {}))
        (d / ".index" / "chunks.lance").mkdir(parents=True)
    (vault / "books" / "lec-dddddd" / "transcript.json").write_text(
        json.dumps({"segments": [{"start": 0}, {"start": 60}, {"start": 120}]}))

    texts = {
        "aaaaaa": {"chunk_id": "a-1", "pdf_page": 346, "printed_page": "346", "_distance": 0.2,
                   "text": "Entropy is a measure of disorder in a system."},
        "dddddd": {"chunk_id": "d-1", "pdf_page": 3, "printed_page": "2:00", "_distance": 0.1,
                   "text": "The professor says entropy always increases in an isolated system."},
    }
    monkeypatch.setattr(D, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q])
    monkeypatch.setattr(D, "_search_index", lambda idx, v, k: [texts[idx.parent.name.split("-")[-1]]])
    monkeypatch.setattr(D, "complete", lambda msgs: (
        "Entropy measures disorder [1]. It never decreases in an isolated system [2].\n"
        "Evidence:\n"
        '[1] "The professor says entropy always increases in an isolated system."\n'
        '[2] "Entropy is a measure of disorder in a system."\n'
        "Concepts: entropy"))

    r = D.answer_collection_doubt(c["id"], "What is entropy?")
    by_title = {s["book_title"]: s for s in r["sources"]}
    assert r["verified"] and set(by_title) == {"Vol 2", "Lecture"}
    assert by_title["Lecture"]["url"] == "https://youtu.be/dQw4w9WgXcQ?t=120"
    assert by_title["Vol 2"]["label"] == "346" and by_title["Vol 2"]["kind"] == "pdf"
    # the model labelled them the wrong way round; the quote decides, so the labels are fixed
    assert by_title["Lecture"]["number"] == 1 and by_title["Vol 2"]["number"] == 2

    name = C.save_collection_doubt(c["id"], r)
    note = (settings.vault_dir / name).read_text()
    cdir = C.find_collection_dir(c["id"])
    assert name.startswith(f"collections/{cdir.name}/doubts/")
    assert f"Collection: [[collections/{cdir.name}/Physics|Physics]]" in note
    assert f"[[collections/{cdir.name}/materials/Lecture|Lecture]] at [2:00](https://youtu.be/dQw4w9WgXcQ?t=120) ✓" in note
    assert "[[entropy]]" in note                       # no concept note exists yet: a plain link to fill in


def _setup_two(vault):
    c = C.create_collection("Physics")
    for slug, bid, title in [("vol1", "aaaaaa", "Vol 1"), ("vol2", "bbbbbb", "Vol 2")]:
        d = make_book(vault, slug, bid, title, collection_id=c["id"])
        (d / ".index" / "chunks.lance").mkdir(parents=True)
    return c


def _hit(i, dist, text):
    return {"chunk_id": str(i), "pdf_page": i, "printed_page": str(i), "_distance": dist, "text": text}


def test_every_material_gets_a_place_in_the_pool(vault):
    from app.agents import collection_doubt as D

    close = [_hit(i, 0.1 + i / 100, "x") for i in range(5)]
    far = [_hit(i, 0.9, "y") for i in range(5)]
    for h in close: h["_meta"] = {"id": "1"}
    for h in far: h["_meta"] = {"id": "2"}
    chosen = D._select([close, far])
    assert len(chosen) == D.TOTAL and {h["_meta"]["id"] for h in chosen} == {"1", "2"}
    assert [h["_distance"] for h in chosen] == sorted(h["_distance"] for h in chosen)


def test_broken_index_is_reported_not_hidden(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = _setup_two(vault)
    def search(idx, v, k):
        if "vol1" in str(idx):
            raise RuntimeError("bad table")
        return [_hit(1, 0.1, "Entropy is a measure of disorder in a system.")]
    monkeypatch.setattr(D, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q])
    monkeypatch.setattr(D, "_search_index", search)
    monkeypatch.setattr(D, "complete", lambda m: 'Entropy measures disorder [1].\nEvidence:\n[1] "Entropy is a measure of disorder in a system."\nConcepts: entropy')
    r = D.answer_collection_doubt(c["id"], "What is entropy?")
    assert r["verified"] and r["warnings"] and "Vol 1" in r["warnings"][0]


def test_missing_evidence_triggers_one_retry(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = _setup_two(vault)
    calls = []
    def complete(msgs):
        calls.append(msgs)
        if len(calls) == 1:
            return "Entropy measures disorder [1]."
        return 'Entropy measures disorder [1].\nEvidence:\n[1] "Entropy is a measure of disorder in a system."\nConcepts: entropy'
    monkeypatch.setattr(D, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q])
    monkeypatch.setattr(D, "_search_index", lambda i, v, k: [_hit(1, 0.1, "Entropy is a measure of disorder in a system.")])
    monkeypatch.setattr(D, "complete", complete)
    r = D.answer_collection_doubt(c["id"], "What is entropy?")
    assert len(calls) == 2 and r["verified"] and r["reason"] is None


def test_reason_when_model_never_quotes(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = _setup_two(vault)
    monkeypatch.setattr(D, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q])
    monkeypatch.setattr(D, "_search_index", lambda i, v, k: [_hit(1, 0.1, "Entropy is a measure of disorder.")])
    monkeypatch.setattr(D, "complete", lambda m: "Entropy measures disorder [1].")
    r = D.answer_collection_doubt(c["id"], "What is entropy?")
    assert not r["verified"] and r["reason"] == "no_evidence"


def test_answer_shows_what_was_retrieved_and_which_quote_failed(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = _setup_two(vault)
    monkeypatch.setattr(D, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q])
    monkeypatch.setattr(D, "_search_index", lambda i, v, k: [_hit(1, 0.1, "Entropy is a measure of disorder.")])
    monkeypatch.setattr(D, "complete", lambda m: 'Claim [1].\nEvidence:\n[1] "A sentence the book never says."\nConcepts: x')
    r = D.answer_collection_doubt(c["id"], "q")
    assert {x["book_title"] for x in r["retrieved"]} == {"Vol 1", "Vol 2"}
    assert r["unmatched_quotes"] == ["A sentence the book never says."] and r["reason"] == "quote_not_found"


def test_planner_adds_one_search_per_concept(monkeypatch):
    from app.agents import collection_doubt as D

    monkeypatch.setattr(D, "complete", lambda m: '1. "conservation of mechanical energy"\n- first law of thermodynamics\n\nfirst law of thermodynamics')
    assert D._plan_queries("How are they related?") == [
        "How are they related?", "conservation of mechanical energy", "first law of thermodynamics"]
    monkeypatch.setattr(D, "complete", lambda m: (_ for _ in ()).throw(D.StudyAssistantError("down")))
    assert D._plan_queries("q") == ["q"]


def test_each_concept_pulls_in_its_own_material(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = _setup_two(vault)
    # the search is keyed on the query text, which this fake embedding returns unchanged
    def search(idx, vec, k):
        if "mechanical" in vec:
            return [_hit(8, 0.2, "Mechanical energy is conserved when only conservative forces act.")] if "vol1" in str(idx) else []
        return [_hit(2, 0.3, "The first law is a statement of energy conservation.")] if "vol2" in str(idx) else []
    monkeypatch.setattr(D, "embed_query", lambda q: q)
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q, "mechanical energy conservation"])
    monkeypatch.setattr(D, "_search_index", search)
    monkeypatch.setattr(D, "complete", lambda m: "x [1].")
    r = D.answer_collection_doubt(c["id"], "first law")
    assert {x["book_title"] for x in r["retrieved"]} == {"Vol 1", "Vol 2"}
    assert r["queries"] == ["first law", "mechanical energy conservation"]


def test_shortened_quote_with_ellipsis_still_verifies(vault, monkeypatch):
    from app.agents import collection_doubt as D

    c = _setup_two(vault)
    text = "The first law of thermodynamics is a statement of energy conservation. It tells us a lot."
    monkeypatch.setattr(D, "embed_query", lambda q: [0.0])
    monkeypatch.setattr(D, "_plan_queries", lambda q: [q])
    monkeypatch.setattr(D, "_search_index", lambda i, v, k: [_hit(1, 0.1, text)])
    monkeypatch.setattr(D, "complete", lambda m: 'Claim [1].\nEvidence:\n[1] "The first law of thermodynamics ... is a statement of energy conservation."\nConcepts: x')
    assert D.answer_collection_doubt(c["id"], "q")["verified"]
    monkeypatch.setattr(D, "complete", lambda m: 'Claim [1].\nEvidence:\n[1] "The first law of thermodynamics ... was invented by Newton in 1700."\nConcepts: x')
    assert not D.answer_collection_doubt(c["id"], "q")["verified"]       # a made-up piece still fails


def test_doubt_links_to_existing_concept_notes_and_materials(vault):
    c = C.create_collection("Physics")
    v1 = make_book(vault, "vol1", "aaaaaa", "Vol 1", collection_id=c["id"])
    make_book(vault, "vol2", "bbbbbb", "Vol 2", collection_id=c["id"])
    (v1 / "concepts").mkdir()
    (v1 / "concepts" / "Mechanical energy.md").write_text("mine")
    (v1 / "doubts").mkdir()
    (v1 / "doubts" / "p372-what-is-energy.md").write_text("mine")
    C.refresh_notes(c["id"])
    result = {"question": "How are they related?", "answer": "Text [1].", "verified": True, "concepts": ["mechanical energy"],
              "sources": [{"number": 1, "book_id": "aaaaaa", "book_title": "Vol 1", "kind": "pdf", "label": "372",
                           "url": None, "quote": "", "verified": True}]}
    note = (settings.vault_dir / C.save_collection_doubt(c["id"], result)).read_text()
    cdir = C.find_collection_dir(c["id"])
    assert f"[[collections/{cdir.name}/materials/Vol 1|Vol 1]] p. 372" in note
    assert "[[books/vol1-aaaaaa/concepts/Mechanical energy|mechanical energy]]" in note
    assert "[[books/vol1-aaaaaa/doubts/p372-what-is-energy|p372-what-is-energy]]" in (cdir / "materials" / "Vol 1.md").read_text()
