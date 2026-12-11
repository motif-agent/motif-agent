import base64
from typing import Any

import pytest

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs.xlsx import _tools, pack
from xlsx_support import cell, row, workbook, worksheet

DATA = base64.b64encode(
    workbook(
        worksheet(
            row(1, cell("A1", "1.50"), cell("B1", "#REF!", kind="e")),
            row(2, cell("A2", "45352", style=0), cell("B2", "1", kind="b")),
        )
    )
).decode("ascii")


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "xlsx",
        "format",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {"xlsx.sheet.extract", "xlsx.table.extract"}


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
            await ctx.tool(tools["xlsx.sheet.extract"], DATA),
            await ctx.tool(tools["xlsx.table.extract"], DATA),
        ]

    sheets, tables = app.run(read)
    assert sheets == [
        {
            "name": "Sheet1",
            "visible": True,
            "cells": [
                {"reference": "A1", "row": 1, "column": 1, "value": "1.50", "formula": None},
                {
                    "reference": "B1",
                    "row": 1,
                    "column": 2,
                    "value": {"code": "#REF!"},
                    "formula": None,
                },
                {"reference": "A2", "row": 2, "column": 1, "value": "45352", "formula": None},
                {"reference": "B2", "row": 2, "column": 2, "value": True, "formula": None},
            ],
            "merged": [],
        }
    ]
    assert tables == [
        {"sheet": "Sheet1", "origin": "A1", "rows": [["1.50", {"code": "#REF!"}], ["45352", True]]}
    ]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("not base64!", "^packs/xlsx/_tools.py: data_base64: not valid base64"),
        (b"bytes", "must be base64 text"),
        (base64.b64encode(b"plain").decode(), "^packs/xlsx/_workbook.py: data: not a ZIP"),
    ],
)
async def test_tools_refuse_bad_input(value: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        await _tools.extract_sheets(value)
    with pytest.raises(ValueError, match=message):
        await _tools.extract_tables(value)
