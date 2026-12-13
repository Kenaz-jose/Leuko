from __future__ import annotations

from collections.abc import Callable

import httpx

from app.config import settings
from app.core.errors import EmbeddingError

# nomic-embed-text works best with these task prefixes
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
BATCH_SIZE = 32


def _embed(inputs: list[str]) -> list[list[float]]:
    url = f"{settings.ollama_base_url}/api/embed"
    try:
        r = httpx.post(
            url,
            json={"model": settings.embedding_model, "input": inputs},
            timeout=120,
        )
        r.raise_for_status()
    except httpx.ConnectError as e:
        raise EmbeddingError(
            f"Cannot reach Ollama at {settings.ollama_base_url}. Is it running?"
        ) from e
    except httpx.HTTPStatusError as e:
        raise EmbeddingError(
            f"Ollama returned {e.response.status_code}: {e.response.text[:200]}. "
            f"Is '{settings.embedding_model}' pulled?"
        ) from e
    return r.json()["embeddings"]


def embed_documents(
    texts: list[str], on_progress: Callable[[int, int], None] | None = None
) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = [DOC_PREFIX + t for t in texts[i : i + BATCH_SIZE]]
        out.extend(_embed(batch))
        if on_progress:
            on_progress(min(i + BATCH_SIZE, len(texts)), len(texts))
    return out


def embed_query(text: str) -> list[float]:
    return _embed([QUERY_PREFIX + text])[0]