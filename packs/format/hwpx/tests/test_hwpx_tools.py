import base64
import io
import zipfile
from typing import Any

import pytest

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs.hwpx import _tools, pack
from motif.packs.hwpx._shared import archive as bounded

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
MANIFEST = (
    '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>'
    '<opf:item id="section0" href="Contents/section0.xml"/></opf:manifest>'
    '<opf:spine><opf:itemref idref="section0"/></opf:spine></opf:package>'
)
SECTION = (
    f'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="{HP}">'
    "<hp:p><hp:run><hp:t>보고서</hp:t></hp:run></hp:p>"
    "<hp:p><hp:run><hp:tbl><hp:tr>"
    "<hp:tc><hp:subList><hp:p><hp:run><hp:t>항목</hp:t></hp:run></hp:p></hp:subList></hp:tc>"
    "<hp:tc><hp:subList><hp:p><hp:run><hp:t>금액</hp:t></hp:run></hp:p></hp:subList></hp:tc>"
    "</hp:tr></hp:tbl></hp:run></hp:p></hs:sec>"
)


def encoded() -> str:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("Contents/content.hpf", MANIFEST)
        archive.writestr("Contents/section0.xml", SECTION)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "hwpx",
        "format",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {"hwpx.text.extract", "hwpx.table.extract"}


def test_agents_call_the_pack_tools_with_base64() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }
    data = encoded()

    @app.agent
    async def read(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["hwpx.text.extract"], data),
            await ctx.tool(tools["hwpx.table.extract"], data),
        ]

    plain, tables = app.run(read)
    assert plain == "보고서\n항목\t금액"
    assert tables == [[["항목", "금액"]]]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("not base64!", "not valid base64"),
        ("\u2212", "^packs/hwpx/_tools.py: data_base64: not valid base64"),
        ("A" * (bounded.MAX_BASE64 + 4), "must be base64 text"),
        (b"bytes", "must be base64 text"),
        (base64.b64encode(b"plain").decode(), "not a ZIP archive"),
    ],
)
async def test_tools_refuse_bad_input(value: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        await _tools.extract_text(value)
    with pytest.raises(ValueError, match=message):
        await _tools.extract_tables(value)
