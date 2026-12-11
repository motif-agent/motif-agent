from typing import Any

from motif.agent import App
from motif.agent.blocks import pii
from motif.agent.packkit import Context
from motif.packs.cn import _tools, pack, patterns


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.locales, pack.languages) == (
        "cn",
        "locale",
        "Apache-2.0",
        ("CN",),
        ("zh",),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "cn.identifier.validate",
        "cn.identifier.detect",
        "cn.identifier.mask",
        "cn.phone.validate",
        "cn.phone.parse",
        "cn.phone.format",
        "cn.postal.validate",
    }


def test_chinese_patterns_extend_the_standard_ones() -> None:
    assert set(patterns.PATTERNS) == set(pii.DEFAULT_PATTERNS) | set(patterns.CHINESE_PATTERNS)
    assert set(patterns.CHINESE_PATTERNS) == {
        "resident_number",
        "mobile_phone",
        "landline_phone",
        "credit_code",
        "passport_number",
    }


def test_an_app_masks_chinese_numbers_with_the_pack_patterns() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    text = "身份证 110101199003071233 手机 13812345678 电话 010-62345678 代码 91110108MA01ABCDEN"

    @app.agent
    async def hide(ctx: Context) -> Any:
        return await pii.mask(ctx, text, patterns=patterns.PATTERNS)

    assert app.run(hide).text == (
        "身份证 [resident_number] 手机 [mobile_phone] 电话 [landline_phone] 代码 [credit_code]"
    )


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
            await ctx.tool(tools["cn.identifier.validate"], "91110108ma01abcden", "credit"),
            await ctx.tool(tools["cn.identifier.detect"], "身份证 110101199003071233"),
            await ctx.tool(tools["cn.identifier.mask"], "110101199003071233", "resident"),
            await ctx.tool(tools["cn.phone.validate"], "+86 138 1234 5678"),
            await ctx.tool(tools["cn.phone.parse"], "010-62345678"),
            await ctx.tool(tools["cn.phone.format"], "0755 2345 6789", international=True),
            await ctx.tool(tools["cn.postal.validate"], "100000"),
        ]

    credit, found, hidden, checked, parsed, formatted, postal = app.run(check)
    assert credit == {"valid": True, "value": "91110108MA01ABCDEN", "reason": None}
    assert [item["kind"] for item in found] == ["resident"]
    assert hidden == "**************1233"
    assert checked["value"] == "138 1234 5678"
    assert parsed == {
        "kind": "landline",
        "area": "010",
        "number": "62345678",
        "value": "+861062345678",
    }
    assert formatted == "+86 755 2345 6789"
    assert postal == {"valid": True, "value": "100000", "reason": None}


async def test_tool_functions_describe_themselves() -> None:
    assert _tools.parse_phone.__doc__
    assert await _tools.format_phone("13812345678") == "138 1234 5678"
