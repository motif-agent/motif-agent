import asyncio
import base64
import importlib
import multiprocessing
from collections.abc import Awaitable, Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from io import BytesIO
from typing import Any, ClassVar, Self

from motif.agent.blocks.common import object_response
from motif.agent.blocks.document.service import (
    MAX_PAGES,
    MEDIA_TYPES,
    ParsedDocument,
    ParseResponseInvalid,
    parsed_document,
)
from motif.agent.blocks.repository.provider import JsonProvider
from motif.agent.sdk import Context, OperationKind
from motif.agent.sdk.errors import install_hint

PARSE_ACTION = "parse"
type Parsing = Callable[["ParseRequest"], Awaitable[Mapping[str, Any]]]


@dataclass(frozen=True)
class ParseRequest:
    source: bytes
    media_type: str


@dataclass(frozen=True)
class ParserProvider(JsonProvider):
    name: str
    parse: Parsing
    module: ClassVar[str] = "blocks/document/provider.py"
    media_types: ClassVar[frozenset[str]] = MEDIA_TYPES
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = PARSE_ACTION

    async def respond(self, payload: Any) -> Any:
        return await self.parse(
            ParseRequest(
                base64.b64decode(payload["data_base64"], validate=True),
                payload["media_type"],
            )
        )

    async def probe(self, request: ParseRequest) -> ParsedDocument:
        payload = document_payload(request.source, request.media_type)
        response = await self.answer_as_runtime(payload)
        return parsed_document(
            request.source, object_response(response, ParseResponseInvalid, self.module)
        )

    @classmethod
    def pymupdf(cls, name: str = "pymupdf", *, executor: ProcessPoolExecutor | None = None) -> Self:
        """Read PDF text with PyMuPDF in a worker process (``executor`` or a fresh one)."""

        async def parse(request: ParseRequest) -> Mapping[str, Any]:
            if request.media_type != "application/pdf":
                raise ValueError("blocks/document/provider.py: media_type: PDF required")
            loop = asyncio.get_running_loop()
            if executor is not None:
                return await loop.run_in_executor(executor, _convert_pdf, request)
            worker = ProcessPoolExecutor(
                max_workers=1, mp_context=multiprocessing.get_context("spawn")
            )
            try:
                return await loop.run_in_executor(worker, _convert_pdf, request)
            finally:
                await asyncio.to_thread(worker.shutdown, cancel_futures=True)

        return cls(name, parse)

    @classmethod
    def docling(cls, name: str = "docling") -> Self:
        """Read PDF pages as Markdown with Docling in a thread."""

        async def parse(request: ParseRequest) -> Mapping[str, Any]:
            return await asyncio.to_thread(_convert_with_docling, request)

        return cls(name, parse)


def document_payload(source: bytes, media_type: str) -> dict[str, str]:
    return {
        "data_base64": base64.b64encode(source).decode("ascii"),
        "media_type": media_type,
    }


async def read_document(
    ctx: Context, provider: ParserProvider, source: bytes, media_type: str
) -> Mapping[str, Any]:
    response = await ctx.invoke(
        OperationKind.INVOKE,
        provider.name,
        PARSE_ACTION,
        document_payload(source, media_type),
    )
    return object_response(response, ParseResponseInvalid, "blocks/document/provider.py")


def _parser_module(module: str, extra: str) -> Any:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as error:
        if error.name != module.partition(".")[0]:
            raise
        raise ImportError(
            f"blocks/document/provider.py: {module}: {install_hint(extra)}"
        ) from error


def _convert_pdf(request: ParseRequest) -> Mapping[str, Any]:
    pymupdf = _parser_module("pymupdf", "pymupdf")
    with pymupdf.open(stream=request.source, filetype="pdf") as document:
        if document.needs_pass or not 1 <= len(document) <= MAX_PAGES:
            raise ValueError(
                "blocks/document/provider.py: document: invalid page count or encryption"
            )
        return {
            "pages": [
                {"number": number, "text": page.get_text()}
                for number, page in enumerate(document, start=1)
            ]
        }


def _convert_with_docling(request: ParseRequest) -> Mapping[str, Any]:
    if request.media_type != "application/pdf":
        raise ValueError("blocks/document/provider.py: media_type: PDF required")
    models = _parser_module("docling.datamodel.base_models", "docling")
    converter = _parser_module("docling.document_converter", "docling")
    stream = models.DocumentStream(name="document.pdf", stream=BytesIO(request.source))
    result = converter.DocumentConverter().convert(stream, max_num_pages=MAX_PAGES)
    document = result.document
    if not 1 <= len(document.pages) <= MAX_PAGES:
        raise ValueError("blocks/document/provider.py: pages: invalid page count")
    return {
        "pages": [
            {"number": number, "text": document.export_to_markdown(page_no=number)}
            for number in sorted(document.pages)
        ]
    }
