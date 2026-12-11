import base64
from typing import Any

import pytest

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs.pptx import _tools, pack
from pptx_support import cell, frame, notes, paragraph, presentation, shape, slide, title

DATA = base64.b64encode(
    presentation(
        slide(title("Plan"), frame([cell("Step"), cell("Owner")])),
        notes_parts={1: notes(shape(paragraph("Mention dates"), placeholder=True))},
    )
).decode("ascii")


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "pptx",
        "format",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {"pptx.text.extract", "pptx.table.extract", "pptx.slide.extract"}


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
            await ctx.tool(tools["pptx.text.extract"], DATA),
            await ctx.tool(tools["pptx.table.extract"], DATA),
            await ctx.tool(tools["pptx.slide.extract"], DATA),
        ]

    plain, tables, slides = app.run(read)
    assert plain == "Plan\nStep\tOwner\nMention dates"
    assert tables == [[["Step", "Owner"]]]
    assert slides == [
        {
            "number": 1,
            "title": "Plan",
            "content": [[["Step", "Owner"]]],
            "notes": "Mention dates",
            "hidden": False,
        }
    ]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("not base64!", "^packs/pptx/_tools.py: data_base64: not valid base64"),
        (b"bytes", "must be base64 text"),
        (base64.b64encode(b"plain").decode(), "^packs/pptx/_presentation.py: data: not a ZIP"),
    ],
)
async def test_tools_refuse_bad_input(value: Any, message: str) -> None:
    for tool in (_tools.extract_text, _tools.extract_tables, _tools.extract_slides):
        with pytest.raises(ValueError, match=message):
            await tool(value)
