import base64
import importlib.util
import sys
from typing import Any

import pytest

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs.pdf import _reader, _tools, pack

OBJECTS = (
    b"<< /Type /Catalog /Pages 2 0 R /Outlines 6 0 R /AcroForm << /Fields [8 0 R] >> >>",
    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
    b" /Resources << /Font << /F1 5 0 R >> >> >>",
    b"<< /Length 34 >>\nstream\nBT /F1 12 Tf 72 720 Td (Hi) Tj ET\nendstream",
    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    b"<< /Type /Outlines /First 7 0 R /Last 7 0 R /Count 1 >>",
    b"<< /Title (Start) /Parent 6 0 R /Dest [3 0 R /Fit] >>",
    b"<< /T (agree) /FT /Btn /V /Yes >>",
    b"<< /Title (Memo) /CreationDate (D:20240102) >>",
)


def document() -> bytes:
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(OBJECTS, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(OBJECTS) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 9 0 R >>\n" % (len(OBJECTS) + 1)
    return bytes(out + b"startxref\n%d\n%%%%EOF\n" % start)


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "pdf",
        "format",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "pdf.text.extract",
        "pdf.metadata.extract",
        "pdf.form.extract",
        "pdf.outline.extract",
    }


def test_agents_call_the_pack_tools_with_base64() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }
    data = base64.b64encode(document()).decode("ascii")

    @app.agent
    async def read(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["pdf.text.extract"], data, layout=True),
            await ctx.tool(tools["pdf.metadata.extract"], data),
            await ctx.tool(tools["pdf.form.extract"], data),
            await ctx.tool(tools["pdf.outline.extract"], data),
        ]

    pages, info, fields, bookmarks = app.run(read)
    assert pages == [{"number": 1, "text": "Hi"}]
    assert info == {
        "title": "Memo",
        "author": None,
        "subject": None,
        "keywords": None,
        "creator": None,
        "producer": None,
        "created": "2024-01-02T00:00:00",
        "modified": None,
        "pages": 1,
        "encrypted": False,
    }
    assert fields == [{"name": "agree", "kind": "checkbox", "value": True}]
    assert bookmarks == [{"title": "Start", "level": 1, "page": 1}]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("not base64!", "not valid base64"),
        ("−", "^packs/pdf/_tools.py: data_base64: not valid base64"),
        ("A" * (_tools.MAX_BASE64 + 4), "must be base64 text"),
        (b"bytes", "must be base64 text"),
        (base64.b64encode(b"plain").decode(), r"unreadable PDF \("),
    ],
)
async def test_tools_refuse_bad_input(value: Any, message: str) -> None:
    for tool in (
        _tools.extract_text,
        _tools.extract_metadata,
        _tools.extract_form,
        _tools.extract_outline,
    ):
        with pytest.raises(ValueError, match=message):
            await tool(value)


def test_without_pypdf_the_import_names_the_pdf_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pypdf", None)
    spec = importlib.util.spec_from_file_location("pdf_reader_without_pypdf", _reader.__file__)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ModuleNotFoundError, match=r"pip install 'motif-agent\[pdf\]'") as raised:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert raised.value.name == "pypdf"
