"""``PptxParser`` for ``document.parse``: one page per slide, read in a worker thread."""

import asyncio
import functools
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
from motif.packs.pptx import _presentation, slide, text
from motif.packs.pptx._shared.archive import Archive

MODULE = "packs/pptx/parser.py"
MEDIA_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
        "application/vnd.openxmlformats-officedocument.presentationml.template",
        "application/vnd.ms-powerpoint.presentation.macroEnabled.12",
        "application/vnd.ms-powerpoint.slideshow.macroEnabled.12",
        "application/vnd.ms-powerpoint.template.macroEnabled.12",
    }
)


def _pages(request: ParseRequest, *, notes: bool) -> Mapping[str, Any]:
    if request.media_type not in MEDIA_TYPES:
        raise ValueError(f"{MODULE}: media_type: {request.media_type!r} is not PPTX")
    with Archive(_presentation.MODULE, request.source) as archive:
        listed = _presentation.slides(archive, notes=notes)
        if len(listed) > MAX_PAGES:
            raise ValueError(f"{MODULE}: slides: more than {MAX_PAGES}, the page limit")
        slides = slide.read(archive, listed)
    pages = []
    for found in slides:
        content = "\n".join(text.lines(found))
        if len(content) > MAX_PAGE_CHARS:
            raise ValueError(
                f"{MODULE}: slide {found.number}: more than {MAX_PAGE_CHARS} characters"
            )
        pages.append({"number": found.number, "text": content})
    return {"pages": pages}


async def _parse(request: ParseRequest, *, notes: bool) -> Mapping[str, Any]:
    return await asyncio.to_thread(_pages, request, notes=notes)


@dataclass(frozen=True)
class PptxParser(ParserProvider):
    """A ``document.parse`` provider: one page per slide, with its notes when ``notes`` is true."""

    name: str = "pptx"
    parse: Parsing = field(init=False, repr=False)
    notes: bool = field(default=False, kw_only=True)
    module: ClassVar[str] = MODULE
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES

    def __post_init__(self) -> None:
        super().__post_init__()
        object.__setattr__(self, "parse", functools.partial(_parse, notes=self.notes))


__all__ = ["MEDIA_TYPES", "PptxParser"]
