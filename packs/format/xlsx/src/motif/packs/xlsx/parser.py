"""``XlsxParser`` for ``document.parse``: pages per sheet, read in a worker thread."""

import asyncio
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, time
from typing import Any, ClassVar

from motif.agent.blocks.document import (
    MAX_PAGE_CHARS,
    MAX_PAGES,
    ParseRequest,
    ParserProvider,
    Parsing,
)
from motif.packs.xlsx import _workbook, sheet, table
from motif.packs.xlsx._shared import pages
from motif.packs.xlsx._shared.archive import Archive
from motif.packs.xlsx.sheet import CellError, Value

MODULE = "packs/xlsx/parser.py"
MEDIA_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.template",
        "application/vnd.ms-excel.sheet.macroEnabled.12",
        "application/vnd.ms-excel.template.macroEnabled.12",
    }
)
BREAKS = re.compile(r"[\t\r\n]")


def _text(value: Value | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, CellError):
        return value.code
    if isinstance(value, date | time):
        return value.isoformat()
    return BREAKS.sub(" ", str(value))


def _page(found: table.Table) -> str:
    return "\n".join("\t".join(_text(value) for value in row) for row in found.rows)


def _pages(request: ParseRequest) -> Mapping[str, Any]:
    if request.media_type not in MEDIA_TYPES:
        raise ValueError(f"{MODULE}: media_type: {request.media_type!r} is not XLSX")
    with Archive(_workbook.MODULE, request.source) as archive:
        book = _workbook.read(archive, None)
        if len(book.sheets) > MAX_PAGES:
            raise ValueError(f"{MODULE}: sheets: more than {MAX_PAGES}, the page limit")
        sheets = sheet.read(archive, book, formulas=False)
    budget = table.Budget()
    texts = (_page(table.grid(found, budget)) for found in sheets)
    return {"pages": pages.numbered(MODULE, texts, limit=MAX_PAGE_CHARS, pages=MAX_PAGES)}


async def _parse(request: ParseRequest) -> Mapping[str, Any]:
    return await asyncio.to_thread(_pages, request)


@dataclass(frozen=True)
class XlsxParser(ParserProvider):
    """A ``document.parse`` provider: a page per sheet, a long one cut into more, tabs in rows."""

    name: str = "xlsx"
    parse: Parsing = field(default_factory=lambda: _parse, init=False, repr=False)
    module: ClassVar[str] = MODULE
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES


__all__ = ["MEDIA_TYPES", "XlsxParser"]
