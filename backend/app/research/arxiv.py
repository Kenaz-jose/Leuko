"""Paper search on arXiv. Free, no API key. Only the keywords are sent."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import httpx

URL = "https://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom"}


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def search(query: str, limit: int = 5) -> list[dict]:
    """Raises httpx.HTTPError or ET.ParseError, so a failed search never looks like "no papers"."""
    words = re.findall(r"[\w-]+", query)[:6]
    if not words:
        return []
    params = {"search_query": " AND ".join(f"all:{w}" for w in words),
              "max_results": limit, "sortBy": "relevance"}
    resp = httpx.get(URL, params=params, timeout=30, follow_redirects=True)
    resp.raise_for_status()
    return [
        {
            "title": _clean(e.findtext("a:title", namespaces=NS)),
            "url": _clean(e.findtext("a:id", namespaces=NS)),
            "year": _clean(e.findtext("a:published", namespaces=NS))[:4],
            "authors": [_clean(a.findtext("a:name", namespaces=NS))
                        for a in e.findall("a:author", NS)][:3],
            "summary": _clean(e.findtext("a:summary", namespaces=NS))[:1500],
        }
        for e in ET.fromstring(resp.text).findall("a:entry", NS)
    ]
