"""python -m app.vault.migrate   (stop the app first)"""
from __future__ import annotations

import re
import shutil
from datetime import datetime

from app.config import settings
from app.ingest.outline import load_outline
from app.vault.books import books_root, _book_dirs
from app.vault.chapters import GENERAL, add_to_hub, chapter_for, chapter_of
from app.vault.notes import _read_doubt


def migrate_book(book_dir) -> None:
    old = [*book_dir.glob("doubts/*.md"), *book_dir.glob("concepts/*.md")]
    if not old:
        return
    if not load_outline(book_dir / ".index"):
        print(f"SKIPPED {book_dir.name}: no outline, re-index this book first")
        return

    doubts = sorted(((p, n) for p in book_dir.glob("doubts/*.md") if (n := _read_doubt(p))),
                    key=lambda x: x[1]["date"])
    plan = {p: chapter_for(book_dir, n["pdf_page"]) for p, n in doubts}
    for c in book_dir.glob("concepts/*.md"):     # goes to the chapter that first asked about it
        plan[c] = next((plan[p] for p, _ in doubts
                        if f"/concepts/{c.stem}|" in p.read_text(encoding="utf-8")), GENERAL)

    moved, renames = [], {}
    for src, chapter in plan.items():
        dst = book_dir / "chapters" / chapter / src.parent.name / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        moved.append(dst)
        renames[f"/{src.parent.name}/{src.stem}"] = (f"/chapters/{chapter}/{src.parent.name}/{src.stem}", chapter)

    for note in moved:
        def fix(m, here=chapter_of(note), is_concept=note.parent.name == "concepts"):
            target = renames.get(m.group(1))
            if not target:
                return m.group(0)
            new, chapter = target
            # automatic links never cross chapters; links the student wrote stay
            own = is_concept and "/concepts/" in new
            if chapter != here and not own:
                return f"{m.group(2)} ({chapter})"
            return f"[[books/{book_dir.name}{new}|{m.group(2)}]]"

        text = note.read_text(encoding="utf-8")
        pattern = rf"\[\[books/{re.escape(book_dir.name)}(/(?:doubts|concepts)/[^|\]]+)\|([^\]]*)\]\]"
        note.write_text(re.sub(pattern, fix, text), encoding="utf-8")
        add_to_hub(book_dir, note, note.stem)
    print(f"{book_dir.name}: moved {len(moved)} notes")


if __name__ == "__main__":
    backup = settings.vault_dir.parent / f"{settings.vault_dir.name}-backup-{datetime.now():%Y%m%d-%H%M%S}"
    shutil.copytree(settings.vault_dir, backup)
    print("Backup:", backup)
    books_root()
    for d in _book_dirs():
        migrate_book(d)
