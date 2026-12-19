from typing import Any

from tystio.agent import App
from tystio.agent.app.pack import find_packs, load_pack
from tystio.agent.sdk import Context
from tystio.packs.jp import _tools, pack

TOOLS = {
    "jp.identifier.validate",
    "jp.identifier.detect",
    "jp.identifier.mask",
    "jp.phone.validate",
    "jp.phone.parse",
    "jp.phone.format",
    "jp.postal.validate",
    "jp.postal.detect",
}


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "jp",
        "locale",
        "Apache-2.0",
        ("ja",),
        ("JP",),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == TOOLS


def test_the_installed_entry_point_finds_this_pack() -> None:
    [found] = [item for item in find_packs() if item.name == "jp"]
    assert found.target == "tystio.packs.jp:pack"
    assert load_pack(found) is pack


def test_agents_call_the_pack_tools() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }

    @app.agent
    async def check(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["jp.identifier.validate"], "7000012050002", "corporate"),
            await ctx.tool(tools["jp.identifier.detect"], "番号 1234 5678 9018"),
            await ctx.tool(tools["jp.identifier.mask"], "123456789018", "individual"),
            await ctx.tool(tools["jp.phone.validate"], "+81 90 1234 5678"),
            await ctx.tool(tools["jp.phone.parse"], "0120-123-456"),
            await ctx.tool(tools["jp.phone.format"], "0312345678"),
            await ctx.tool(tools["jp.postal.validate"], "〒1008994"),
            await ctx.tool(tools["jp.postal.detect"], "〒100-8994 東京都"),
        ]

    corporate, found, hidden, checked, parsed, formatted, code, codes = app.run(check)
    assert corporate == {"valid": True, "value": "7000012050002", "reason": None}
    assert [item["kind"] for item in found] == ["individual"]
    assert hidden == "**** **** 9018"
    assert checked["value"] == "+819012345678"
    assert parsed == {"kind": "freephone", "value": "+81120123456", "national": "0120-123-456"}
    assert formatted == "03-1234-5678"
    assert code["value"] == "100-8994"
    assert [item["value"] for item in codes] == ["100-8994"]


def test_tool_functions_describe_themselves() -> None:
    assert all(
        function.__doc__
        for function in (
            _tools.validate_identifier,
            _tools.detect_identifiers,
            _tools.mask_identifier,
            _tools.validate_phone,
            _tools.parse_phone,
            _tools.format_phone,
            _tools.validate_postal,
            _tools.detect_postal,
        )
    )
