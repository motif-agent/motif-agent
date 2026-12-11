import base64
from typing import Any

import pytest

from docx_support import cell, document, para, style, styles, table, tablerow
from motif.agent import App
from motif.agent.packkit import Context
from motif.packs.docx import _tools, pack

DATA = base64.b64encode(
    document(
        para("Report", style="Heading1"),
        table(tablerow(cell(para("Item")), cell(para("Amount")))),
        style_part=styles(style("Heading1", "heading 1", outline=0)),
    )
).decode("ascii")


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "docx",
        "format",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {"docx.text.extract", "docx.table.extract", "docx.body.extract"}


def test_agents_call_the_pack_tools_with_base64() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }

    @app.agent
    async def read(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["docx.text.extract"], DATA),
            await ctx.tool(tools["docx.table.extract"], DATA),
            await ctx.tool(tools["docx.body.extract"], DATA),
        ]

    plain, tables, blocks = app.run(read)
    assert plain == "Report\nItem\tAmount"
    assert tables == [[["Item", "Amount"]]]
    assert blocks == [
        {"text": "Report", "style": "heading 1", "heading": 1, "item": None},
        [["Item", "Amount"]],
    ]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("not base64!", "^packs/docx/_tools.py: data_base64: not valid base64"),
        (b"bytes", "must be base64 text"),
        (base64.b64encode(b"plain").decode(), "^packs/docx/_document.py: data: not a ZIP"),
    ],
)
async def test_tools_refuse_bad_input(value: Any, message: str) -> None:
    for tool in (_tools.extract_text, _tools.extract_tables, _tools.extract_body):
        with pytest.raises(ValueError, match=message):
            await tool(value)
