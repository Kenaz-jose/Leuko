from __future__ import annotations

import hashlib
import json
import sys
import threading
from pathlib import Path

import lancedb

from app.config import settings
from app.ingest.embedder import embed_documents, embed_query
from app.vault.notes import list_doubt_notes

TABLE = "doubts"
_LOCK = threading.Lock()


def _reusable_quotes(note: dict) -> list[dict]:
    """The verified book quotes of a note, or [] if the note must not be reused."""
    if not (note["covered"] and note["verified"]):
        return []
    return [
        {"pdf_page": s["pdf_page"], "printed_page": s["printed_page"], "quote": s["quote"]}
        for s in note["sources"]
        if s["verified"] and s["quote"]
    ]


def _signature(note: dict, quotes: list[dict]) -> str:
    # changes when the question, the quotes or the embedding model change
    raw = json.dumps([settings.embedding_model, note["question"], quotes],
                     sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _open_table(index_dir: Path):
    try:
        return lancedb.connect(str(index_dir)).open_table(TABLE)
    except Exception:                 # the table does not exist yet
        return None


def _sql_list(ids) -> str:
    return ", ".join("'" + i.replace("'", "''") + "'" for i in ids)


def sync_doubt_index(book_dir: Path) -> int:
    """Make the index match the notes on disk. Returns how many questions were embedded."""
    index_dir = book_dir / ".index"
    index_dir.mkdir(exist_ok=True)

    with _LOCK:                       # two requests must not sync at the same moment
        wanted: dict[str, tuple[dict, list[dict]]] = {}
        for note in list_doubt_notes(book_dir):
            quotes = _reusable_quotes(note)
            if quotes:
                wanted.setdefault(note["id"], (note, quotes))

        table = _open_table(index_dir)
        have = {r["id"]: r["sig"] for r in table.search().limit(100_000).to_list()} if table else {}

        changed = {i for i, (n, q) in wanted.items() if have.get(i) != _signature(n, q)}
        remove = (set(have) - set(wanted)) | (changed & set(have))
        if table is not None and remove:
            table.delete(f"id IN ({_sql_list(remove)})")

        add = sorted(changed)
        if add:
            vectors = embed_documents([wanted[i][0]["question"] for i in add])
            rows = [
                {
                    "id": i,
                    "note": wanted[i][0]["note"],
                    "question": wanted[i][0]["question"],
                    "pdf_page": wanted[i][0]["pdf_page"] or 0,
                    "printed_page": wanted[i][0]["printed_page"] or "",
                    "quotes": json.dumps(wanted[i][1], ensure_ascii=False),
                    "sig": _signature(*wanted[i]),
                    "vector": v,
                }
                for i, v in zip(add, vectors)
            ]
            if table is None:
                lancedb.connect(str(index_dir)).create_table(TABLE, data=rows)
            else:
                table.add(rows)
        return len(add)


def search_doubts(book_dir: Path, question: str, k: int = 3) -> list[dict]:
    table = _open_table(book_dir / ".index")
    if table is None:                 # deleted or rebuilt index: restore it from the notes
        sync_doubt_index(book_dir)
        table = _open_table(book_dir / ".index")
    if table is None:                 # no reusable notes yet
        return []
    hits = table.search(embed_query(question)).limit(k).to_list()
    for h in hits:
        h["quotes"] = json.loads(h["quotes"])
    return hits


if __name__ == "__main__":
    # python -m app.index.doubt_index sync   <book_dir>
    # python -m app.index.doubt_index search <book_dir> "<question>"
    cmd, book_dir = sys.argv[1], Path(sys.argv[2])
    if cmd == "sync":
        added = sync_doubt_index(book_dir)
        table = _open_table(book_dir / ".index")
        print(f"embedded {added}; index now holds {table.count_rows() if table else 0} past doubts")
    elif cmd == "search":
        for h in search_doubts(book_dir, sys.argv[3]):
            print(f"dist={h['_distance']:.3f}  {h['question']}  ({h['note']})")