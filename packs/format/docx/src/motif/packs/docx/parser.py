"""``DocxParser`` for ``document.parse``: pages per section, read in a worker thread."""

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
from motif.packs.docx import _walk, body
from motif.packs.docx._shared import pages

MODULE = "packs/docx/parser.py"
MEDIA_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
        "application/vnd.ms-word.document.macroEnabled.12",
        "application/vnd.ms-word.template.macroEnabled.12",
    }
)


def _pages(request: ParseRequest) -> Mapping[str, Any]:
    if request.media_type not in MEDIA_TYPES:
        raise ValueError(f"{MODULE}: media_type: {request.media_type!r} is not DOCX")
    sections = body.read(request.source)
    if len(sections) > MAX_PAGES:
        raise ValueError(f"{MODULE}: sections: more than {MAX_PAGES}, the page limit")
    texts = (
        "\n".join(line for block in section for line in _walk.lines(block)) for section in sections
    )
    return {"pages": pages.numbered(MODULE, texts, limit=MAX_PAGE_CHARS, pages=MAX_PAGES)}


async def _parse(request: ParseRequest) -> Mapping[str, Any]:
    return await asyncio.to_thread(_pages, request)


@dataclass(frozen=True)
class DocxParser(ParserProvider):
    """A ``document.parse`` provider: a page per DOCX section, a long one cut into more."""

    name: str = "docx"
    parse: Parsing = field(default_factory=lambda: _parse, init=False, repr=False)
    module: ClassVar[str] = MODULE
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES


__all__ = ["MEDIA_TYPES", "DocxParser"]
