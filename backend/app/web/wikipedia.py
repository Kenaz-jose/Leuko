"""Look up a topic on Wikipedia when the book does not explain it. Free, no API key."""
from __future__ import annotations

import httpx

# Simple English first: its wording already suits a student who is stuck
SITES = ("https://simple.wikipedia.org/w/api.php", "https://en.wikipedia.org/w/api.php")
HEADERS = {"User-Agent": "Leuko-study-assistant/0.1 (local study app)"}


def lookup(term: str, limit: int = 2) -> list[dict]:
    """Returns [{title, url, text}]. An empty list if nothing is found or there is no internet."""
    term = term.strip()[:80]
    if not term:
        return []
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrsearch": term,
        "gsrlimit": limit, "prop": "extracts|info", "exintro": 1, "explaintext": 1,
        "exlimit": limit, "inprop": "url",
    }
    for site in SITES:
        try:
            resp = httpx.get(site, params=params, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
        except (httpx.HTTPError, ValueError):
            continue
        found = [
            {"title": p["title"], "url": p["fullurl"], "text": p["extract"][:1500]}
            for p in sorted(pages.values(), key=lambda p: p.get("index", 0))
            if len(p.get("extract", "")) > 100 and p.get("fullurl")
        ]
        if found:
            return found
    return []
