"""Journal and preprint search on OpenAlex. A free key (SA_OPENALEX_API_KEY) raises the daily limit."""
from __future__ import annotations

import re

import httpx

from app.config import settings

URL = "https://api.openalex.org/works"


def _abstract(index: dict | None) -> str:
    """OpenAlex stores abstracts as {word: [positions]}."""
    words = sorted((pos, word) for word, places in (index or {}).items() for pos in places)
    return " ".join(word for _, word in words)


def search(query: str, limit: int = 15) -> list[dict]:
    return _works({"search": query[:200], "per_page": limit})


def neighbours(work_id: str) -> list[dict]:
    """What a paper cites, and what cites it."""
    return [w for relation in ("cited_by", "cites")          # references, then citations
            for w in _works({"filter": f"{relation}:{work_id}", "per_page": 50})]


def _works(params: dict) -> list[dict]:
    if settings.openalex_api_key:
        params["api_key"] = settings.openalex_api_key
    resp = httpx.get(URL, params=params, timeout=30)
    resp.raise_for_status()
    return [
        {
            "title": w["display_name"],
            "type": w.get("type") or "",
            "refs": [r.rsplit("/", 1)[-1] for r in w.get("referenced_works") or []],
            "id": w["id"].rsplit("/", 1)[-1],
            "url": w.get("doi") or w["id"],
            "year": str(w.get("publication_year") or ""),
            "authors": [a["author"]["display_name"] for a in w.get("authorships", [])[:3]],
            "summary": _abstract(w.get("abstract_inverted_index"))[:1500],
        }
        for w in resp.json().get("results", []) if w.get("display_name")
    ]


def lookup(title_or_doi: str) -> list[dict]:
    """The paper the researcher means: by DOI if one is given, else by title."""
    doi = re.search(r"10\.\d{4,9}/\S+", title_or_doi)
    if doi:
        return _works({"filter": f"doi:{doi.group(0).rstrip('.')}"})
    return _works({"search": re.sub(r"[^\w\s-]", " ", title_or_doi)[:200], "per_page": 3})


def related(work_id: str, relation: str) -> list[dict]:
    """relation: "cites" (later papers citing it) or "cited_by" (its references)."""
    return _works({"filter": f"{relation}:{work_id}", "per_page": 40})


def sharing(refs: list[str]) -> list[dict]:
    """Papers that cite any of these works: candidates that share references."""
    return _works({"filter": "cites:" + "|".join(refs[:40]), "per_page": 100})


def lookup_id(work_id: str) -> list[dict]:
    return _works({"filter": f"openalex:{work_id}"})
