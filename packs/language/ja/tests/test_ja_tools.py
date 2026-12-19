import json
from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.app.pack import find_packs, load_pack
from tystio.agent.sdk import Context
from tystio.packs.ja import _tools, pack

TOOLS = {"ja.number.parse", "ja.number.extract", "ja.period.parse", "ja.quantity.parse"}


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.languages, pack.locales, pack.license) == (
        "ja",
        "language",
        ("ja",),
        (),
        "Apache-2.0",
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == TOOLS


def test_the_installed_entry_point_finds_this_pack() -> None:
    [found] = [item for item in find_packs() if item.name == "ja"]
    assert found.target == "tystio.packs.ja:pack"
    assert load_pack(found) is pack


def test_an_app_that_includes_the_pack_lets_agents_call_its_tools() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools: dict[str, Any] = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }

    @app.agent
    async def read(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["ja.number.parse"], "三億五千万"),
            await ctx.tool(tools["ja.number.extract"], "家賃は15万円"),
            await ctx.tool(tools["ja.period.parse"], "1年3ヶ月"),
            await ctx.tool(tools["ja.quantity.parse"], "2.5キログラム"),
        ]

    parsed, extracted, length, amount = app.run(read)
    assert parsed["value"] == "350000000"
    assert [item["value"] for item in extracted] == ["150000"]
    assert length["value"] == "P1Y3M"
    assert (amount["value"], amount["unit"]) == ("2.5", "kg")
    json.dumps([parsed, extracted, length, amount])


async def test_tool_functions_describe_themselves() -> None:
    assert all(
        function.__doc__
        for function in (
            _tools.parse_number,
            _tools.extract_numbers,
            _tools.parse_period,
            _tools.parse_quantity,
        )
    )


async def test_tool_functions_refuse_absurdly_long_numbers_with_a_prefixed_error() -> None:
    with pytest.raises(ValueError, match=r"^packs/ja/number.py: text: "):
        await _tools.parse_number("1" * 41)
    with pytest.raises(ValueError, match=r"^packs/ja/period.py: text: "):
        await _tools.parse_period("1" * 41 + "日")
    with pytest.raises(ValueError, match=r"^packs/ja/quantity.py: text: "):
        await _tools.parse_quantity("1" * 41 + "kg")
    assert await _tools.extract_numbers("1" * 41 + "円") == []
