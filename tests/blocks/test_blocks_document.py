import base64
import hashlib
import importlib
from collections.abc import Iterator, Mapping
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, cast

import pytest

from block_fakes import plain, running, scripted
from tystio.agent.blocks import document
from tystio.agent.blocks.document import (
    PARSE_PROMPT,
    ParsedDocument,
    ParsedPage,
    ParseRequest,
    ParseResponseInvalid,
    ParserProvider,
)
from tystio.agent.blocks.document.service import MAX_BYTES, MAX_PAGE_CHARS, MAX_PAGES
from tystio.agent.blocks.repository.model import ModelRequest
from tystio.agent.kernel.operation import MediationDenied

PDF = b"%PDF-1.7 fake document bytes"
DIGEST = hashlib.sha256(PDF).hexdigest()
TWO_PAGES = {"pages": [{"number": 1, "text": "first"}, {"number": 2, "text": ""}]}


class Parser:
    def __init__(self, response: Any = None) -> None:
        self.response = TWO_PAGES if response is None else response
        self.requests: list[ParseRequest] = []

    async def parse(self, request: ParseRequest) -> Mapping[str, Any]:
        self.requests.append(request)
        return cast(Mapping[str, Any], self.response)

    def provider(self) -> ParserProvider:
        return ParserProvider("parser", self.parse)


async def test_document_parse_with_a_parser_provider_sends_the_bytes() -> None:
    parser = Parser()
    provider = parser.provider()
    async with running(provider) as ctx:
        parsed = await document.parse(ctx, PDF, provider=provider)
    assert parsed == ParsedDocument(DIGEST, (ParsedPage(1, "first"), ParsedPage(2, "")))
    assert parser.requests == [ParseRequest(PDF, "application/pdf")]


async def test_document_parse_with_a_model_sends_base64_and_limits() -> None:
    model = scripted({"pages": [{"number": 1, "text": "scanned"}]})
    image = b"\x89PNG\r\n\x1a\n image"
    async with running(model.provider) as ctx:
        parsed = await document.parse(ctx, image, provider=model.provider, media_type="image/png")
    assert parsed.pages == (ParsedPage(1, "scanned"),)
    assert parsed.source_digest == hashlib.sha256(image).hexdigest()
    assert plain(model.requests) == [
        ModelRequest(
            PARSE_PROMPT,
            {"data_base64": base64.b64encode(image).decode("ascii"), "media_type": "image/png"},
            {"task": "parse", "maximum_pages": MAX_PAGES},
        )
    ]


@pytest.mark.parametrize(
    ("source", "media_type", "message"),
    [
        (b"", "application/pdf", "source: invalid byte size"),
        (b"x" * (MAX_BYTES + 1), "application/pdf", "source: invalid byte size"),
        (bytearray(b"%PDF"), "application/pdf", "source: invalid byte size"),
        ("%PDF", "application/pdf", "source: invalid byte size"),
        (PDF, "text/html", "media_type: unsupported type"),
        (PDF, "image/gif", "media_type: unsupported type"),
    ],
)
async def test_document_parse_refuses_bad_sources_before_calling(
    source: Any, media_type: str, message: str
) -> None:
    parser = Parser()
    provider = parser.provider()
    async with running(provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await document.parse(ctx, source, provider=provider, media_type=media_type)
    assert parser.requests == []


async def test_document_parse_accepts_the_size_and_page_limits() -> None:
    pages = {"pages": [{"number": n, "text": "x" * MAX_PAGE_CHARS} for n in range(1, 101)]}
    provider = Parser(pages).provider()
    source = b"x" * MAX_BYTES
    async with running(provider) as ctx:
        parsed = await document.parse(ctx, source, provider=provider, media_type="image/jpeg")
    assert len(parsed.pages) == MAX_PAGES


def page(number: Any, text: Any = "t") -> dict[str, Any]:
    return {"number": number, "text": text}


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ({}, "pages: must contain 1 to 100 entries"),
        ({"pages": []}, "pages: must contain 1 to 100 entries"),
        ({"pages": {"1": "t"}}, "pages: must contain 1 to 100 entries"),
        ({"pages": [page(n) for n in range(1, 102)]}, "pages: must contain 1 to 100 entries"),
        ({"pages": ["text"]}, "page: must have an integer number"),
        ({"pages": [page(True)]}, "page: must have an integer number"),
        ({"pages": [page(1.0)]}, "page: must have an integer number"),
        ({"pages": [{"text": "t"}]}, "page: must have an integer number"),
        ({"pages": [page(0)]}, "page: invalid number or text"),
        ({"pages": [page(1), page(3)]}, "page: invalid number or text"),
        ({"pages": [page(2), page(1)]}, "page: invalid number or text"),
        ({"pages": [page(1, None)]}, "page: invalid number or text"),
        ({"pages": [page(1, "x" * (MAX_PAGE_CHARS + 1))]}, "page: invalid number or text"),
        ("pages", "must be a JSON object"),
    ],
)
async def test_document_parse_refuses_an_invalid_parse(response: Any, message: str) -> None:
    provider = Parser(response).provider()
    async with running(provider) as ctx:
        with pytest.raises(ParseResponseInvalid, match=message):
            await document.parse(ctx, PDF, provider=provider)


async def test_document_parse_with_an_unregistered_provider_is_denied() -> None:
    parser = Parser()
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await document.parse(ctx, PDF, provider=parser.provider())
    assert parser.requests == []


class LooseParser(ParserProvider):
    media_types = {"text/plain"}  # type: ignore[assignment]


async def test_document_parse_refuses_a_provider_of_another_kind_or_loose_media_types() -> None:
    parser = Parser()
    async with running() as ctx:
        with pytest.raises(ValueError, match=r"^blocks/document/block.py: provider: must"):
            await document.parse(ctx, PDF, provider=SimpleNamespace(media_types=frozenset()))  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="media_types must be a frozenset"):
            await document.parse(ctx, PDF, provider=LooseParser("loose", parser.parse))
    assert parser.requests == []


class FakePage:
    def __init__(self, text: str) -> None:
        self.text = text

    def get_text(self) -> str:
        return self.text


class FakePdf:
    def __init__(self, texts: list[str], needs_pass: bool = False) -> None:
        self.pages = [FakePage(text) for text in texts]
        self.needs_pass = needs_pass

    def __enter__(self) -> "FakePdf":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def __len__(self) -> int:
        return len(self.pages)

    def __iter__(self) -> Iterator[FakePage]:
        return iter(self.pages)


def fake_modules(monkeypatch: pytest.MonkeyPatch, modules: Mapping[str, Any]) -> list[str]:
    imported: list[str] = []
    real = importlib.import_module

    def import_module(name: str, package: str | None = None) -> Any:
        if name in modules:
            imported.append(name)
            found = modules[name]
            if isinstance(found, BaseException):
                raise found
            return found
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", import_module)
    return imported


def fake_pymupdf(document: FakePdf, opened: list[tuple[bytes, str]]) -> SimpleNamespace:
    def open_document(*, stream: bytes, filetype: str) -> FakePdf:
        opened.append((stream, filetype))
        return document

    return SimpleNamespace(open=open_document)


async def test_pymupdf_provider_extracts_pages_through_the_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[tuple[bytes, str]] = []
    fake_modules(monkeypatch, {"pymupdf": fake_pymupdf(FakePdf(["one", "two"]), opened)})
    with ThreadPoolExecutor(max_workers=1) as threads:
        provider = ParserProvider.pymupdf(executor=cast(ProcessPoolExecutor, threads))
        assert provider.name == "pymupdf"
        async with running(provider) as ctx:
            parsed = await document.parse(ctx, PDF, provider=provider)
    assert parsed.pages == (ParsedPage(1, "one"), ParsedPage(2, "two"))
    assert opened == [(PDF, "pdf")]


@pytest.mark.parametrize(
    "document", [FakePdf(["secret"], needs_pass=True), FakePdf([]), FakePdf(["p"] * 101)]
)
async def test_pymupdf_provider_refuses_encrypted_or_oversized_documents(
    monkeypatch: pytest.MonkeyPatch, document: FakePdf
) -> None:
    fake_modules(monkeypatch, {"pymupdf": fake_pymupdf(document, [])})
    with ThreadPoolExecutor(max_workers=1) as threads:
        provider = ParserProvider.pymupdf("pdf", executor=cast(ProcessPoolExecutor, threads))
        with pytest.raises(ValueError, match="invalid page count or encryption"):
            await provider.parse(ParseRequest(PDF, "application/pdf"))


async def test_pymupdf_provider_needs_a_pdf_and_names_the_missing_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = ParserProvider.pymupdf()
    with pytest.raises(ValueError, match="media_type: PDF required"):
        await provider.parse(ParseRequest(b"\x89PNG", "image/png"))
    fake_modules(monkeypatch, {"pymupdf": ModuleNotFoundError("gone", name="pymupdf")})
    with ThreadPoolExecutor(max_workers=1) as threads:
        provider = ParserProvider.pymupdf(executor=cast(ProcessPoolExecutor, threads))
        with pytest.raises(ImportError, match=r"pip install 'tystio-agent\[pymupdf\]'"):
            await provider.parse(ParseRequest(PDF, "application/pdf"))


async def test_a_parser_module_failing_on_its_own_import_is_not_reported_as_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_modules(monkeypatch, {"pymupdf": ModuleNotFoundError("inner", name="frontend")})
    with ThreadPoolExecutor(max_workers=1) as threads:
        provider = ParserProvider.pymupdf(executor=cast(ProcessPoolExecutor, threads))
        with pytest.raises(ModuleNotFoundError, match="inner"):
            await provider.parse(ParseRequest(PDF, "application/pdf"))


class FakeDocling:
    def __init__(self, page_numbers: list[int]) -> None:
        self.pages = {number: object() for number in page_numbers}
        self.streams: list[Any] = []

    def export_to_markdown(self, *, page_no: int) -> str:
        return f"# page {page_no}"

    def modules(self) -> dict[str, Any]:
        document = self

        class DocumentStream:
            def __init__(self, *, name: str, stream: Any) -> None:
                self.name = name
                self.data = stream.read()

        class DocumentConverter:
            def convert(self, stream: Any, *, max_num_pages: int) -> Any:
                document.streams.append((stream.name, stream.data, max_num_pages))
                return SimpleNamespace(document=document)

        return {
            "docling.datamodel.base_models": SimpleNamespace(DocumentStream=DocumentStream),
            "docling.document_converter": SimpleNamespace(DocumentConverter=DocumentConverter),
        }


async def test_docling_provider_exports_each_page_as_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    docling = FakeDocling([2, 1])
    fake_modules(monkeypatch, docling.modules())
    provider = ParserProvider.docling()
    async with running(provider) as ctx:
        parsed = await document.parse(ctx, PDF, provider=provider)
    assert parsed.pages == (ParsedPage(1, "# page 1"), ParsedPage(2, "# page 2"))
    assert docling.streams == [("document.pdf", PDF, MAX_PAGES)]


async def test_docling_provider_refuses_bad_page_counts_and_non_pdfs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_modules(monkeypatch, FakeDocling([]).modules())
    provider = ParserProvider.docling("docling-x")
    with pytest.raises(ValueError, match="pages: invalid page count"):
        await provider.parse(ParseRequest(PDF, "application/pdf"))
    with pytest.raises(ValueError, match="media_type: PDF required"):
        await provider.parse(ParseRequest(PDF, "image/png"))


async def test_docling_provider_names_the_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    missing = ModuleNotFoundError("No module named 'docling'", name="docling")
    fake_modules(monkeypatch, {"docling.datamodel.base_models": missing})
    with pytest.raises(ImportError, match=r"pip install 'tystio-agent\[docling\]'"):
        await ParserProvider.docling().parse(ParseRequest(PDF, "application/pdf"))


async def test_document_parse_with_a_model_asks_again_within_its_attempts() -> None:
    model = scripted({"pages": []}, {"pages": [{"number": 1, "text": "second"}]})
    async with running(model.provider) as ctx:
        parsed = await document.parse(ctx, PDF, provider=model.provider, attempts=2, prompt="")
    assert parsed.pages == (ParsedPage(1, "second"),)
    assert model.calls == 2
    assert plain(model.requests)[0].instruction == PARSE_PROMPT


async def test_document_parse_reports_the_last_invalid_answer_and_checks_attempts() -> None:
    model = scripted({"pages": []}, {"pages": "none"})
    async with running(model.provider) as ctx:
        with pytest.raises(ParseResponseInvalid, match="pages: must contain"):
            await document.parse(ctx, PDF, provider=model.provider, attempts=2)
        with pytest.raises(ValueError, match="attempts: must be at least 1"):
            await document.parse(ctx, PDF, provider=model.provider, attempts=0)
    assert model.calls == 2
