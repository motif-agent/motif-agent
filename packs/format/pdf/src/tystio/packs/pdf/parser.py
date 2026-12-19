"""``PdfParser`` for ``document.parse``: one page per PDF page, read off the event loop."""

import asyncio
from collections.abc import Mapping
from concurrent.futures import Executor
from dataclasses import dataclass, field
from functools import partial
from typing import Any, ClassVar

from pypdf import PdfReader

from tystio.agent.blocks.document import MAX_PAGES, ParseRequest, ParserProvider, Parsing
from tystio.packs.pdf import _reader

MODULE = "packs/pdf/parser.py"
MEDIA_TYPES = frozenset({"application/pdf"})


def _read(reader: PdfReader) -> Mapping[str, Any]:
    count = len(reader.pages)
    if count > MAX_PAGES:
        raise _reader.PdfRefused(f"{MODULE}: pages: {count} is more than {MAX_PAGES}")
    budget = _reader.Budget()
    pages = [
        {"number": number, "text": _reader.page_text(page, number, layout=False, budget=budget)}
        for number, page in enumerate(reader.pages, start=1)
    ]
    return {"pages": pages}


def pages(request: ParseRequest, password: str | None) -> Mapping[str, Any]:
    """The ``document.parse`` response; module level so a process pool can run it."""
    if request.media_type not in MEDIA_TYPES:
        raise ValueError(f"{MODULE}: media_type: {request.media_type!r} is not PDF")
    return _reader.read(request.source, _read, password=password)


async def _parse(
    request: ParseRequest, *, password: str | None, executor: Executor | None
) -> Mapping[str, Any]:
    if executor is None:
        return await asyncio.to_thread(pages, request, password)
    return await asyncio.get_running_loop().run_in_executor(executor, pages, request, password)


@dataclass(frozen=True)
class PdfParser(ParserProvider):
    """A ``document.parse`` provider on pypdf; ``executor`` (a process pool) isolates the work."""

    name: str = "pdf"
    password: str | None = field(default=None, repr=False, compare=False, kw_only=True)
    executor: Executor | None = field(default=None, repr=False, compare=False, kw_only=True)
    parse: Parsing = field(init=False, repr=False)
    module: ClassVar[str] = MODULE
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES

    def __post_init__(self) -> None:
        super().__post_init__()
        _reader.require_password(self.password)
        reading = partial(_parse, password=self.password, executor=self.executor)
        object.__setattr__(self, "parse", reading)


__all__ = ["MEDIA_TYPES", "PdfParser"]
