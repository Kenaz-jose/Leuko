from __future__ import annotations

import re
from datetime import datetime

import pymupdf
import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.config import settings
from app.research import bucket, find, openalex, report, similar
from app.research.claims import split_claims

router = APIRouter(tags=["research"])


class Idea(BaseModel):
    idea: str = Field(min_length=20, max_length=4000)


@router.get("/research/info")
def info():
    return {"model": settings.chat_model, "local": settings.chat_model.startswith("ollama")}


@router.post("/research/claims")
def claims(body: Idea):
    return split_claims(body.idea)


class Find(BaseModel):
    goal: str = Field(min_length=10, max_length=4000)
    queries: list[str] = Field(min_length=1, max_length=5)


class Paper(BaseModel):
    title: str
    url: str
    summary: str = ""


class Check(BaseModel):
    claims: list[str] = Field(min_length=1, max_length=5)
    papers: list[Paper] = Field(min_length=1, max_length=80)


def _record(title: str, lines: list[str]) -> str:
    """A dated note in the vault of what was asked and found."""
    folder = settings.vault_dir / "research"
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "research"
    path = folder / f"{now:%Y-%m-%d-%H%M%S}-{slug}.md"
    path.write_text("\n".join([f"# {title}", "", *lines]) + "\n", encoding="utf-8")
    return f"research/{path.name}"


@router.post("/research/queries")
def queries(body: Idea):
    return find.queries(body.idea)


@router.post("/research/find")
def find_papers(body: Find):
    searches = [q.strip() for q in body.queries if q.strip()]
    papers, warnings = find.find(body.goal, searches)
    note = _record(body.goal[:100], ["Searches: " + "; ".join(searches), "", *warnings,
                   *[f"- {p['match']}: [{p['title']}]({p['url']}) ({p['year']})" for p in papers]])
    return {"papers": papers, "warnings": warnings, "note": note}


@router.post("/research/check")
def check_claims(body: Check):
    papers = [p.model_dump() for p in body.papers]
    results = [find.check(c.strip(), papers) for c in body.claims if c.strip()]
    lines = []
    for r in results:
        lines += [f"## {r['claim']}", "", r["verdict"], ""]
        lines += [f"- {e['stance']}: \"{e['quote']}\" [{e['title']}]({e['url']})" for e in r["evidence"]]
    _record("Claim check", lines)
    return results


class Seed(BaseModel):
    id: str = Field(default="", pattern=r"^(W\d+)?$")
    title: str = Field(min_length=5, max_length=500)
    summary: str = Field(min_length=100, max_length=6000)


class Similar(BaseModel):
    seed: Seed
    motive: str = Field(min_length=15, max_length=600)
    searches: list[str] = Field(min_length=1, max_length=5)
    liked: list[str] = []
    rejected: list[str] = []


@router.get("/research/paper")
def paper(q: str):
    try:
        return openalex.lookup(q)[:3]
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Could not reach OpenAlex. Paste the title and abstract instead.")


@router.post("/research/analyze")
def analyze(body: Seed):
    return similar.analyze(body.title, body.summary)


@router.post("/research/similar")
def find_similar(body: Similar):
    searches = [q.strip() for q in body.searches if q.strip()]
    liked = [i for i in body.liked if re.fullmatch(r"W\d+", i)]
    log: list[str] = []
    papers, warnings, refs = similar.similar(body.seed.model_dump(), body.motive, searches, liked,
                                             body.rejected, log)
    note = _record(f"Similar to {body.seed.title[:80]}", [f"Motive: {body.motive}", "", *warnings,
                   *[f"- {p['score']}/10: [{p['title']}]({p['url']}) ({p['year']})" for p in papers
                     if (p["score"] or 0) >= 6], "", *[f"    {line}" for line in log]])
    return {"papers": papers, "warnings": warnings, "note": note, "log": log, "refs": refs}


class Text(BaseModel):
    text: str = Field(min_length=2, max_length=2000)


def _found(work, *args):
    try:
        return work(*args)
    except FileNotFoundError:
        raise HTTPException(404, "That collection no longer exists.")


@router.get("/research/collections")
def collections_list():
    return bucket.listing()


@router.post("/research/collections")
def collections_create(body: Text):
    return bucket.create(body.text.strip())


@router.get("/research/collections/{cid}")
def collections_get(cid: str):
    return _found(bucket.load, cid)


@router.post("/research/collections/{cid}/papers")
def collections_add(cid: str, paper: Paper):
    return _found(bucket.add, cid, paper.model_dump())


@router.delete("/research/collections/{cid}/papers/{key}")
def collections_remove(cid: str, key: str):
    return _found(bucket.remove, cid, key)


@router.post("/research/collections/{cid}/upload")
def collections_upload(cid: str, file: UploadFile = File(...)):
    data = file.file.read(30_000_001)
    if len(data) > 30_000_000:
        raise HTTPException(413, "The PDF is larger than 30 MB.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = [page.get_text() for page in doc]
            text = " ".join(" ".join(p.split()) for p in pages)
    except Exception:
        raise HTTPException(400, "That file could not be read as a PDF.")
    if len(text) < 200:
        raise HTTPException(400, "No text found. Scanned PDFs are not supported here yet.")
    title = (file.filename or "Uploaded paper").removesuffix(".pdf")
    return _found(bucket.add, cid, {"title": title, "url": "", "summary": text[:600], "text": text[:200_000], "pages": pages[:60]})


@router.post("/research/collections/{cid}/ask")
def collections_ask(cid: str, body: Text):
    return _found(bucket.ask, cid, body.text)


@router.post("/research/collections/{cid}/papers/{key}/report")
def paper_report(cid: str, key: str, redo: bool = False):
    paper = next((p for p in _found(bucket.load, cid)["papers"] if p["key"] == key), None)
    if not paper or not paper.get("pages"):
        raise HTTPException(400, "Upload the PDF of this paper (again, if you added it earlier) to get a report.")
    result = report.make(paper["title"], paper["pages"], redo)
    current = bucket.load(cid)          # reload: the collection may have changed while the model worked
    for p in current["papers"]:
        if p["key"] == key:
            p["report"] = result
    return bucket.save(current)
