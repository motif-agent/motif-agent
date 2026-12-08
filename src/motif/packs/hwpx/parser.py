"""``HwpxParser``: a ``document.parse`` provider for HWPX documents.

``document.parse(ctx, data, provider=HwpxParser(), media_type="application/hwp+zip")``, once
the runtime has the provider: ``Runtime.development(providers=[HwpxParser()])``. HWPX has no
fixed pages, so each section becomes one page, with the text ``text.extract`` gives for it.
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.document import ParseRequest, ParserProvider
from motif.agent.blocks.parse_document.provider import Parsing
from motif.agent.blocks.parse_document.service import MAX_PAGE_CHARS, MAX_PAGES
from motif.packs.hwpx import _archive, _body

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
    pages = []
    for number, section in enumerate(sections, start=1):
        text = "\n".join(_body.section_lines(section))
        if len(text) > MAX_PAGE_CHARS:
            raise ValueError(f"{MODULE}: section {number}: more than {MAX_PAGE_CHARS} characters")
        pages.append({"number": number, "text": text})
    return {"pages": pages}


async def _parse(request: ParseRequest) -> Mapping[str, Any]:
    return await asyncio.to_thread(_pages, request)


@dataclass(frozen=True)
class HwpxParser(ParserProvider):
    """Read HWPX sections as pages, in this process, with no extra dependency."""

    name: str = "hwpx"
    parse: Parsing = field(default_factory=lambda: _parse, init=False, repr=False)
    module: ClassVar[str] = MODULE
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES


__all__ = ["MEDIA_TYPES", "HwpxParser"]
