from __future__ import annotations

import sys
from pathlib import Path

import lancedb

from app.config import settings
from app.ingest.chunker import Chunk, chunk_book
from app.ingest.embedder import embed_documents, embed_query
from app.ingest.parser import parse_pdf

TABLE = "chunks"


def build_index(chunks: list[Chunk], index_dir: Path, on_progress=None) -> int:
    index_dir.mkdir(parents=True, exist_ok=True)

    def progress(done: int, total: int) -> None:
        if on_progress:
            on_progress(done, total)
        else:
            print(f"\rembedding {done}/{total}", end="", flush=True)

    vectors = embed_documents([c.text for c in chunks], on_progress=progress)
    rows = [
        {
            "chunk_id": c.chunk_id,
            "pdf_page": c.pdf_page,
            "printed_page": c.printed_page or "",   # "" instead of None keeps the schema stable
            "text": c.text,
            "embedding_model": settings.embedding_model,
            "vector": v,
        }
        for c, v in zip(chunks, vectors)
    ]
    db = lancedb.connect(str(index_dir))
    db.create_table(TABLE, data=rows, mode="overwrite")
    return len(rows)


def search(index_dir: Path, question: str, k: int = 5) -> list[dict]:
    table = lancedb.connect(str(index_dir)).open_table(TABLE)
    return table.search(embed_query(question)).limit(k).to_list()

def get_page_chunks(index_dir: Path, pdf_page: int) -> list[dict]:
    """All chunks of one PDF page, in reading order."""
    table = lancedb.connect(str(index_dir)).open_table(TABLE)
    rows = table.search().where(f"pdf_page = {int(pdf_page)}").limit(50).to_list()
    return sorted(rows, key=lambda r: r["chunk_id"])

if __name__ == "__main__":
    # python -m app.index.vector_store build <pdf> <index_dir>
    # python -m app.index.vector_store search <index_dir> "<question>"
    cmd = sys.argv[1]
    if cmd == "build":
        book = parse_pdf(sys.argv[2])
        n = build_index(chunk_book(book), Path(sys.argv[3]))
        print(f"indexed {n} chunks")
    elif cmd == "search":
        for hit in search(Path(sys.argv[2]), sys.argv[3]):
            print(f"\npdf={hit['pdf_page']} printed={hit['printed_page']} "
                  f"dist={hit['_distance']:.3f}\n{hit['text'][:200]}...")