import json

import pytest

from app.config import settings
from app.vault import bridges as B
from app.vault import collections as C
from app.vault.books import write_meta

GROUPS = [("heat", "thermal", "temperature"), ("work", "energy"), ("charge", "capacitor", "electric")]
calls = []


def fake_embed(texts):
    calls.append(len(texts))
    return [[sum(t.lower().count(w) for w in g) + 0.01 for g in GROUPS] for t in texts]


@pytest.fixture()
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "vault_dir", tmp_path)
    monkeypatch.setattr(settings, "embedding_model", "fake", raising=False)
    monkeypatch.setattr(B, "embed_documents", fake_embed)
    calls.clear()
    return tmp_path


def book(vault, slug, bid, title, cid):
    d = vault / "books" / f"{slug}-{bid}"
    (d / "concepts").mkdir(parents=True)
    write_meta(d, {"id": bid, "title": title, "status": "ready", "file_hash": bid * 8, "collection_id": cid})
    return d


def note(d, name, body):
    f = d / "concepts" / f"{name}.md"
    f.write_text(f"---\nbook: x\n---\n# {name}\n{body}\n")
    return f


@pytest.fixture()
def pair(vault):
    c = C.create_collection("Physics")
    v1 = book(vault, "vol1", "aaaaaa", "Vol 1", c["id"])
    v2 = book(vault, "vol2", "bbbbbb", "Vol 2", c["id"])
    note(v1, "Internal heat", "Thermal energy of a body, its temperature and heat flow.")
    note(v1, "Capacitance", "A capacitor stores electric charge for a given voltage.")
    note(v2, "Thermal equilibrium", "Two bodies at the same temperature exchange no heat.")
    return c["id"], v1, v2


def test_suggests_the_cross_material_pair_and_nothing_else(pair):
    cid, v1, v2 = pair
    out = B.find_bridges(cid)
    assert out["concept_count"] == 3 and out["material_count"] == 2
    assert len(out["bridges"]) == 1
    b = out["bridges"][0]
    assert {b["a"]["name"], b["b"]["name"]} == {"Internal heat", "Thermal equilibrium"}
    assert {b["a"]["material"], b["b"]["material"]} == {"Vol 1", "Vol 2"}


def test_one_material_cannot_bridge(vault):
    c = C.create_collection("Physics")
    v1 = book(vault, "vol1", "aaaaaa", "Vol 1", c["id"])
    note(v1, "A", "heat and temperature in a thermal body")
    note(v1, "B", "thermal heat in the temperature field")
    assert B.find_bridges(c["id"])["bridges"] == []


def test_same_name_is_left_to_shared_concept_notes(vault):
    c = C.create_collection("Physics")
    note(book(vault, "vol1", "aaaaaa", "Vol 1", c["id"]), "Entropy", "heat and thermal temperature disorder")
    note(book(vault, "vol2", "bbbbbb", "Vol 2", c["id"]), "entropy", "heat and thermal temperature disorder")
    assert B.find_bridges(c["id"])["bridges"] == []


def test_vectors_are_cached_and_edits_are_re_embedded(pair):
    cid, v1, _ = pair
    B.find_bridges(cid); B.find_bridges(cid)
    assert calls == [3]                                   # second call used the cache
    note(v1, "Capacitance", "A capacitor stores electric charge for a given voltage. New sentence.")
    B.find_bridges(cid)
    assert calls == [3, 1]                                # only the edited note


def test_accept_writes_both_notes_keeps_student_text_and_is_idempotent(pair):
    cid, v1, v2 = pair
    b = B.find_bridges(cid)["bridges"][0]
    a_file, b_file = (v1 / "concepts" / "Internal heat.md"), (v2 / "concepts" / "Thermal equilibrium.md")
    before = a_file.read_text()
    B.accept_bridge(cid, b["a"]["id"], b["b"]["id"])
    B.accept_bridge(cid, b["a"]["id"], b["b"]["id"])
    a_text = a_file.read_text()
    assert a_text.startswith(before.rstrip("\n"))
    assert a_text.count("[[books/vol2-bbbbbb/concepts/Thermal equilibrium|Thermal equilibrium (Vol 2)]]") == 1
    assert "[[books/vol1-aaaaaa/concepts/Internal heat|Internal heat (Vol 1)]]" in b_file.read_text()
    assert B.find_bridges(cid)["bridges"] == []           # linked pairs are not suggested again


def test_undo_restores_the_note(pair):
    cid, v1, v2 = pair
    b = B.find_bridges(cid)["bridges"][0]
    a_file = v1 / "concepts" / "Internal heat.md"
    before = a_file.read_text()
    B.accept_bridge(cid, b["a"]["id"], b["b"]["id"])
    B.undo_bridge(cid, b["a"]["id"], b["b"]["id"])
    assert a_file.read_text().strip() == before.strip() and "leuko:related" not in a_file.read_text()
    assert len(B.find_bridges(cid)["bridges"]) == 1        # suggested again, since it is no longer linked


def test_dismissed_pair_never_returns(pair):
    cid, _, _ = pair
    b = B.find_bridges(cid)["bridges"][0]
    B.dismiss_bridge(cid, b["a"]["id"], b["b"]["id"])
    assert B.find_bridges(cid)["bridges"] == []


def test_a_link_the_student_wrote_by_hand_counts(pair):
    cid, v1, _ = pair
    f = v1 / "concepts" / "Internal heat.md"
    f.write_text(f.read_text() + "\nSee also [[Thermal equilibrium]].\n")
    assert B.find_bridges(cid)["bridges"] == []


def test_only_collection_concept_notes_can_be_edited(pair, vault):
    cid, v1, _ = pair
    outside = vault / "secret.md"
    outside.write_text("private")
    with pytest.raises(B.BridgeError):
        B.accept_bridge(cid, "secret.md", "books/vol1-aaaaaa/concepts/Internal heat.md")
    with pytest.raises(B.BridgeError):
        B.accept_bridge(cid, "../secret.md", "books/vol1-aaaaaa/concepts/Internal heat.md")
    assert outside.read_text() == "private"
