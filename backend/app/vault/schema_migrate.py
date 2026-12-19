"""python -m app.vault.schema_migrate [--dry-run]   (stop the app first)

Adds `chapter:` and `tags:` to every existing note under books/*/chapters/.
Safe to run twice: notes that already have the fields are left alone.
Only the header is touched; the body of a note is never rewritten.
"""
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path

from app.vault.schema import add_missing_fields


def migrate_book(book_dir: Path, dry_run: bool = False) -> tuple[int, int]:
    changed = skipped = 0
    for note in sorted(set((book_dir / "chapters").glob("*/**/*.md"))):
        rel = note.relative_to(book_dir / "chapters")
        chapter = rel.parts[0]
        folder = rel.parts[1] if len(rel.parts) > 2 else ""
        text = note.read_text(encoding="utf-8") if note.stat().st_size else ""
        if not text.strip():
            print(f"  skipped (empty file): {note.relative_to(book_dir)}")
            skipped += 1
            continue
        new = add_missing_fields(text, chapter, folder, note.stem)
        if new is None:
            continue
        changed += 1
        if not dry_run:
            tmp = note.with_name(f".{note.name}.tmp")
            tmp.write_text(new, encoding="utf-8")
            tmp.replace(note)
    return changed, skipped


def main(root: Path, dry_run: bool) -> None:
    books = [d for d in sorted((root / "books").iterdir()) if (d / "chapters").is_dir()]
    if not dry_run:
        backup = root.parent / f"{root.name}-notes-backup-{datetime.now():%Y%m%d-%H%M%S}"
        for d in books:        # notes only: no PDFs, no indexes
            shutil.copytree(d / "chapters", backup / d.name / "chapters")
        print("Backup of notes:", backup)
    for d in books:
        changed, skipped = migrate_book(d, dry_run)
        print(f"{d.name}: {'would update' if dry_run else 'updated'} {changed} notes, skipped {skipped}")

    for d in sorted((root / "books").iterdir()):
        old = [*d.glob("doubts/*.md"), *d.glob("concepts/*.md")]
        if old:
            print(f"NOTE {d.name}: {len(old)} notes still sit outside chapters/ "
                  f"(run python -m app.vault.migrate first)")


if __name__ == "__main__":
    from app.config import settings
    main(settings.vault_dir, "--dry-run" in sys.argv)
