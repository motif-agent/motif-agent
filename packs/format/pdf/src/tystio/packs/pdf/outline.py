"""A PDF's outline (bookmarks) in reading order, with each entry's depth and target page."""

from dataclasses import dataclass
from typing import Any

from pypdf import PdfReader
from pypdf.generic import Destination

from tystio.packs.pdf import _reader

MODULE = "packs/pdf/outline.py"
MAX_TITLE_CHARS = 4096


@dataclass(frozen=True)
class Bookmark:
    title: str
    level: int
    page: int | None


def _bookmark(reader: PdfReader, entry: Destination, level: int) -> Bookmark:
    title = str(entry.title or "")
    if len(title) > MAX_TITLE_CHARS:
        raise _reader.PdfRefused(f"{MODULE}: title: more than {MAX_TITLE_CHARS} characters")
    index = reader.get_destination_page_number(entry)
    return Bookmark(title, level, None if index is None else index + 1)


def _bookmarks(reader: PdfReader) -> tuple[Bookmark, ...]:
    pending: list[tuple[Any, int]] = [(entry, 1) for entry in reversed(reader.outline)]
    found: list[Bookmark] = []
    while pending:
        entry, level = pending.pop()
        if isinstance(entry, list):
            pending.extend((child, level + 1) for child in reversed(entry))
            continue
        found.append(_bookmark(reader, entry, level))
    return tuple(found)


def extract(data: bytes, *, password: str | None = None) -> tuple[Bookmark, ...]:
    """Entries from level 1; ``page`` is 1-based and ``None`` for a target that is not a page."""
    return _reader.read(data, _bookmarks, password=password)


__all__ = ["Bookmark", "extract"]
