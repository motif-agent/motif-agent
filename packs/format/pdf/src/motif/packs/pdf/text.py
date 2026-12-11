"""The text of a PDF's pages, one entry per page, with limits on pages, characters and decoding."""

from dataclasses import dataclass

from pypdf import PdfReader

from motif.packs.pdf import _reader
from motif.packs.pdf._shared.checks import require_count, require_flag

MODULE = "packs/pdf/text.py"
MAX_TEXT_CHARS = 1_000_000


@dataclass(frozen=True)
class PageText:
    number: int
    text: str


@dataclass(frozen=True)
class _Range:
    first: int
    last: int | None
    layout: bool

    def pages(self, reader: PdfReader) -> tuple[PageText, ...]:
        count = len(reader.pages)
        last = count if self.last is None else self.last
        if last > count:
            raise _reader.PdfRefused(f"{MODULE}: last: the PDF has {count} pages")
        if self.first > last:
            raise _reader.PdfRefused(f"{MODULE}: first: the PDF has {count} pages")
        budget = _reader.Budget()
        found: list[PageText] = []
        total = 0
        for number in range(self.first, last + 1):
            page = reader.pages[number - 1]
            text = _reader.page_text(page, number, layout=self.layout, budget=budget)
            total += len(text)
            if total > MAX_TEXT_CHARS:
                raise _reader.PdfRefused(f"{MODULE}: data: more than {MAX_TEXT_CHARS} characters")
            found.append(PageText(number, text))
        return tuple(found)


def extract(
    data: bytes,
    *,
    first: int = 1,
    last: int | None = None,
    layout: bool = False,
    password: str | None = None,
) -> tuple[PageText, ...]:
    """Pages ``first`` to ``last`` (1-based, inclusive; ``None`` is the final page) in order."""
    require_count(MODULE, "first", first, at_least=1)
    if last is not None:
        require_count(MODULE, "last", last, at_least=first)
    require_flag(MODULE, "layout", layout)
    return _reader.read(data, _Range(first, last, layout).pages, password=password)


__all__ = ["PageText", "extract"]
