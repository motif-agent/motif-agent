"""``HwpxParser`` for ``document.parse``: pages per section, read in a worker thread."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.document import (
    MAX_PAGE_CHARS,
    MAX_PAGES,
    ParseRequest,
    ParserProvider,
    Parsing,
)
from motif.packs.hwpx import _archive, _body
from motif.packs.hwpx._shared import pages

MODULE = "packs/hwpx/parser.py"
MEDIA_TYPES = frozenset(
    {"application/hwp+zip", "application/vnd.hancom.hwpx", "application/haansofthwpx"}
)


def _pages(request: ParseRequest) -> Mapping[str, Any]:
    if request.media_type not in MEDIA_TYPES:
        raise ValueError(f"{MODULE}: media_type: {request.media_type!r} is not HWPX")
    sections = _archive.sections(request.source)
    if len(sections) > MAX_PAGES:
        raise ValueError(f"{MODULE}: sections: more than {MAX_PAGES}, the page limit")
    budget = _body.Budget(MODULE)
    texts = ("\n".join(_body.section_lines(section, budget)) for section in sections)
    return {"pages": pages.numbered(MODULE, texts, limit=MAX_PAGE_CHARS, pages=MAX_PAGES)}


async def _parse(request: ParseRequest) -> Mapping[str, Any]:
    return await asyncio.to_thread(_pages, request)


@dataclass(frozen=True)
class HwpxParser(ParserProvider):
    """A ``document.parse`` provider: a page per HWPX section, a long one cut into more."""

    name: str = "hwpx"
    parse: Parsing = field(default_factory=lambda: _parse, init=False, repr=False)
    module: ClassVar[str] = MODULE
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES


__all__ = ["MEDIA_TYPES", "HwpxParser"]
