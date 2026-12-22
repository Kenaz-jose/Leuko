import json

import pytest

from app.config import settings
from app.vault import bridges as B
from app.vault import collections as C
from app.vault import ideas as I
from app.vault.books import write_meta

GROUPS = [("heat", "thermal", "temperature"), ("work", "energy"), ("charge", "capacitor", "electric")]


def vec(text):
    return [sum(text.lower().count(w) for w in g) + 0.01 for g in GROUPS]


@pytest.fixture()
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "vault_dir", tmp_path / "StudyVault", raising=False)
    (tmp_path / "StudyVault").mkdir()
    monkeypatch.setattr(settings, "embedding_model", "fake", raising=False)
    monkeypatch.setattr(B, "embed_documents", lambda texts: [vec(t) for t in texts])
    monkeypatch.setattr(I, "embed_query", lambda t: vec(t))
    return tmp_path / "StudyVault"


def book(vault, slug, bid, title, cid, **extra):
    d = vault / "books" / f"{slug}-{bid}"
    (d / "concepts").mkdir(parents=True)
    (d / "doubts").mkdir()
    (d / ".index" / "chunks.lance").mkdir(parents=True)
    write_meta(d, {"id": bid, "title": title, "status": "ready", "file_hash": bid * 8, "collection_id": cid, **extra})
    return d


@pytest.fixture()
def setup(vault, monkeypatch):
    c = C.create_collection("Physics")
    v1 = book(vault, "vol1", "aaaaaa", "Vol 1", c["id"])
    v2 = book(vault, "vol2", "bbbbbb", "Vol 2", c["id"])
    (v1 / "concepts" / "Thermal body.md").write_text("# Thermal body\nHeat and temperature of a thermal body.\n")
    (v2 / "concepts" / "Equilibrium.md").write_text("# Equilibrium\nTwo bodies at one temperature exchange no heat.\n")
    (v2 / "concepts" / "Capacitance.md").write_text("# Capacitance\nA capacitor stores electric charge.\n")
    (v1 / "doubts" / "p012-what-is-heat.md").write_text("---\nbook: x\n---\n# What is heat in a thermal body?\nHeat is thermal energy flowing between bodies.\n")
    (v2 / "doubts" / "p050-what-is-a-capacitor.md").write_text("# What is a capacitor?\nA capacitor stores electric charge.\n")
    cdir = C.find_collection_dir(c["id"])
    (cdir / "doubts").mkdir()
    (cdir / "doubts" / "how-does-heat-flow-ab12.md").write_text("# How does heat flow between thermal bodies?\nHeat flows from hot to cold.\n")

    chunks = {
        "aaaaaa": [{"chunk_id": "1", "pdf_page": 12, "printed_page": "12", "_distance": 0.2, "text": "Heat is thermal energy in transit."}],
        "bbbbbb": [{"chunk_id": "2", "pdf_page": 100, "printed_page": "98", "_distance": 0.1, "text": "Temperature and heat at equilibrium."}],
    }
    monkeypatch.setattr(I, "_search_index", lambda idx, v, k: chunks[idx.parent.name.split("-")[-1]])
    return c["id"]


def test_starting_points_list_concepts_and_every_doubt(setup):
    out = I.list_starting_points(setup)
    assert [c["name"] for c in out["concepts"]] == ["Capacitance", "Equilibrium", "Thermal body"]
    assert {d["name"] for d in out["doubts"]} == {
        "What is heat in a thermal body?", "What is a capacitor?", "How does heat flow between thermal bodies?"}
    assert {d["material"] for d in out["doubts"]} == {"Vol 1", "Vol 2", "Whole collection"}


def test_explore_from_a_concept(setup):
    cid = setup
    start = next(c for c in I.list_starting_points(cid)["concepts"] if c["name"] == "Thermal body")
    r = I.explore(cid, "concept", start["id"])
    assert r["start"]["label"] == "Thermal body"
    assert [c["name"] for c in r["concepts"]] == ["Equilibrium"]            # not itself, not the capacitor
    assert {d["name"] for d in r["doubts"]} == {"What is heat in a thermal body?", "How does heat flow between thermal bodies?"}
    assert [p["book_title"] for p in r["passages"]] == ["Vol 2", "Vol 1"]    # closest first, from both books
    assert r["concepts"][0]["obsidian"].startswith("obsidian://open?vault=StudyVault&file=books/")


def test_explore_from_a_doubt_excludes_itself(setup):
    cid = setup
    start = next(d for d in I.list_starting_points(cid)["doubts"] if d["name"] == "What is heat in a thermal body?")
    r = I.explore(cid, "doubt", start["id"])
    assert "What is heat in a thermal body?" not in {d["name"] for d in r["doubts"]}
    assert "How does heat flow between thermal bodies?" in {d["name"] for d in r["doubts"]}


def test_explore_free_text_and_validation(setup):
    r = I.explore(setup, "text", "  thermal   heat ")
    assert r["start"] == {"kind": "text", "id": None, "label": "thermal heat"}
    assert r["concepts"] and r["passages"]
    for bad in [("text", "ab"), ("concept", "books/nope.md"), ("other", "x")]:
        with pytest.raises(B.BridgeError):
            I.explore(setup, *bad)


def test_passages_report_a_broken_index(setup, monkeypatch):
    def search(idx, v, k):
        if "vol1" in str(idx):
            raise RuntimeError("bad")
        return [{"chunk_id": "2", "pdf_page": 1, "printed_page": "1", "_distance": 0.1, "text": "t"}]
    monkeypatch.setattr(I, "_search_index", search)
    r = I.explore(setup, "text", "heat and temperature")
    assert len(r["passages"]) == 1 and "Vol 1" in r["warnings"][0]


def test_video_passage_carries_its_start_time(vault, monkeypatch):
    c = C.create_collection("Physics")
    d = book(vault, "lec", "dddddd", "Lecture", c["id"], kind="video", video_id="dQw4w9WgXcQ")
    (d / "transcript.json").write_text(json.dumps({"segments": [{"start": 0}, {"start": 60}, {"start": 120}]}))
    monkeypatch.setattr(I, "_search_index", lambda i, v, k: [{"chunk_id": "x", "pdf_page": 3, "printed_page": "2:00", "_distance": 0.1, "text": "t"}])
    p = I.explore(c["id"], "text", "entropy")["passages"][0]
    assert (p["kind"], p["label"], p["start"]) == ("video", "2:00", 120.0)
