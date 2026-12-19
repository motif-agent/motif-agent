import json
from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.app.pack import find_packs, load_pack
from tystio.agent.sdk import Context
from tystio.packs.ko import _tools, pack

TOOLS = {
    "ko.number.parse",
    "ko.number.extract",
    "ko.period.parse",
    "ko.quantity.parse",
    "ko.hangul.decompose",
    "ko.hangul.compose",
}


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.languages, pack.license) == (
        "ko",
        "language",
        ("ko",),
        "Apache-2.0",
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == TOOLS


def test_the_installed_entry_point_finds_this_pack() -> None:
    [found] = [item for item in find_packs() if item.name == "ko"]
    assert found.target == "tystio.packs.ko:pack"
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
            await ctx.tool(tools["ko.number.parse"], "삼억 오천만"),
            await ctx.tool(tools["ko.number.extract"], "월세 150만 원"),
            await ctx.tool(tools["ko.period.parse"], "1년 2개월"),
            await ctx.tool(tools["ko.quantity.parse"], "2.5킬로"),
            await ctx.tool(tools["ko.hangul.decompose"], "한글", initials=True),
            await ctx.tool(tools["ko.hangul.compose"], "ㅎㅏㄴㄱㅡㄹ"),
        ]

    parsed, extracted, length, amount, initials, joined = app.run(read)
    assert parsed["value"] == "350000000"
    assert [item["value"] for item in extracted] == ["1500000"]
    assert length["value"] == "P1Y2M"
    assert (amount["value"], amount["unit"]) == ("2.5", "kg")
    assert (initials, joined) == ("ㅎㄱ", "한글")
    json.dumps([parsed, extracted, length, amount])


async def test_tool_functions_describe_themselves() -> None:
    assert _tools.parse_number.__doc__
    assert await _tools.compose_hangul("ㄱㅏ") == "가"


async def test_tool_functions_refuse_absurdly_long_numbers_with_a_prefixed_error() -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/number.py: text: "):
        await _tools.parse_number("1" * 41)
    with pytest.raises(ValueError, match=r"^packs/ko/period.py: text: "):
        await _tools.parse_period("1" * 41 + "일")
    with pytest.raises(ValueError, match=r"^packs/ko/quantity.py: text: "):
        await _tools.parse_quantity("1" * 41 + "kg")
    assert await _tools.extract_numbers("1" * 41 + "원") == []
