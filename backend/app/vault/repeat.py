"""The same question asked again updates its note instead of creating another one."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

_POINTING = {"this", "that", "these", "those", "it", "here"}    # meaning depends on the page
_KEEP = re.compile(r"^## My notes\b.*?(?=^<!-- leuko:|\Z)|^<!-- leuko:(\w+):begin -->.*?<!-- leuko:\1:end -->", re.M | re.S)


def _key(text: str) -> str:
    return " ".join(w for w in re.split(r"[\W_]+", text.casefold()) if w not in {"", "a", "an", "the"})


def find_same(folder: Path, question: str, page: int | None = None) -> Path | None:
    key = _key(question)
    for path in sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)$", text, re.M)
        if not key or not title or _key(title.group(1)) != key:
            continue
        if _POINTING & set(key.split()) and f"\npdf_page: {page}\n" not in text:
            continue
        return path
    return None


def rewrite(path: Path, text: str) -> None:
    """Replace the answer, keep the student's "My notes" and linked blocks, and save the old version."""
    old = path.read_text(encoding="utf-8")
    history = path.parent / ".leuko-history"            # hidden from Obsidian
    history.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    (history / f"{path.stem}-{stamp}.txt").write_text(old, encoding="utf-8")
    for kept in _KEEP.finditer(old):
        text = text.rstrip("\n") + "\n\n" + kept.group(0).rstrip() + "\n"
    tmp = path.with_name(path.name + ".leuko-tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
