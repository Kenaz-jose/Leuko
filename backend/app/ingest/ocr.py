"""Scanned books: add an invisible text layer so the app can read, search and highlight them."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable

import pymupdf

from app.config import settings
from app.core.errors import OcrError

SCANNED_SHARE = 0.5      # OCR when fewer than half of the pages have text


def needs_ocr(pdf: Path) -> bool:
    with pymupdf.open(pdf) as doc:
        if doc.needs_pass or doc.page_count == 0:
            return False
        with_text = sum(len(p.get_text("text").strip()) > 20 for p in doc)
        return with_text < SCANNED_SHARE * doc.page_count


def ocr_pdf(src: Path, dst: Path, on_progress: Callable[[int, int], None] | None = None) -> None:
    try:
        import ocrmypdf
        from ocrmypdf.exceptions import EncryptedPdfError, MissingDependencyError
        from app.ingest import ocr_progress
    except ImportError as e:
        raise OcrError("OCR needs the 'ocrmypdf' package: run  pip install ocrmypdf") from e

    ocr_progress.callback = on_progress
    try:
        ocrmypdf.ocr(
            src, dst,
            language=settings.ocr_language,
            skip_text=True,                 # pages that already have text are left alone
            rotate_pages=True,
            output_type="pdf",
            optimize=0,
            jobs=max(1, min(4, (os.cpu_count() or 2) - 1)),
            progress_bar=True,
            plugins=["app.ingest.ocr_progress"],
        )
    except MissingDependencyError as e:
        raise OcrError(
            f"OCR needs extra programs ({e}). On Ubuntu: sudo apt install tesseract-ocr ghostscript"
            + ("" if settings.ocr_language == "eng" else f" tesseract-ocr-{settings.ocr_language}")
        ) from e
    except EncryptedPdfError as e:
        raise OcrError("This PDF is protected and cannot be read.") from e
    except Exception as e:
        raise OcrError(f"OCR failed: {e}") from e
    finally:
        ocr_progress.callback = None


def make_searchable(book_dir: Path, on_progress: Callable[[int, int], None] | None = None,
                    on_start: Callable[[], None] | None = None) -> bool:
    """Replace source.pdf by a searchable copy; the untouched scan is kept as source-original.pdf."""
    pdf = book_dir / "source.pdf"
    if not needs_ocr(pdf):
        return False
    if on_start:
        on_start()
    original = book_dir / "source-original.pdf"
    if not original.exists():
        shutil.copy2(pdf, original)
    tmp = book_dir / ".index" / "ocr.tmp.pdf"
    tmp.parent.mkdir(exist_ok=True)
    ocr_pdf(original, tmp, on_progress)
    os.replace(tmp, pdf)
    return True
