"""ocrmypdf plugin: reports "page X of Y" while it reads scanned pages."""
from __future__ import annotations

from collections.abc import Callable

from ocrmypdf import hookimpl

callback: Callable[[int, int], None] | None = None


class _Bar:
    def __init__(self, *, total=None, desc=None, unit=None, disable=False, **_):
        self.total, self.done = int(total or 0), 0
        self.active = (desc or "").lower().startswith("ocr")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def update(self, n=1, *, completed=None):
        self.done += n
        if self.active and callback and self.total:
            callback(int(min(self.done, self.total)), self.total)


@hookimpl
def get_progressbar_class():
    return _Bar
