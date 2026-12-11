from typing import Any

from motif.agent import App
from motif.agent.blocks import pii
from motif.agent.packkit import Context
from motif.packs.us import _tools, pack, patterns


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.locales, pack.languages) == (
        "us",
        "locale",
        "Apache-2.0",
        ("US",),
        ("en",),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "us.identifier.validate",
        "us.identifier.detect",
        "us.identifier.mask",
        "us.phone.validate",
        "us.phone.parse",
        "us.phone.format",
        "us.postal.validate",
        "us.routing.validate",
    }


def test_us_patterns_extend_the_standard_ones() -> None:
    assert set(patterns.PATTERNS) == set(pii.DEFAULT_PATTERNS) | set(patterns.US_PATTERNS)
    assert set(patterns.US_PATTERNS) == {
        "social_security_number",
        "taxpayer_number",
        "employer_number",
        "phone_number",
    }


def test_an_app_masks_us_numbers_with_the_pack_patterns() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    text = "SSN 123-45-6789 ITIN 912-70-1234 EIN 12-3456789 phone (202) 555-0123"

    @app.agent
    async def hide(ctx: Context) -> Any:
        return await pii.mask(ctx, text, patterns=patterns.PATTERNS)

    assert app.run(hide).text == (
        "SSN [social_security_number] ITIN [taxpayer_number] EIN [employer_number] "
        "phone [phone_number]"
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
            await ctx.tool(tools["us.identifier.validate"], "123456789", "social"),
            await ctx.tool(tools["us.identifier.detect"], "EIN 12-3456789"),
            await ctx.tool(tools["us.identifier.mask"], "123-45-6789", "social"),
            await ctx.tool(tools["us.phone.validate"], "+1 202 555 0123"),
            await ctx.tool(tools["us.phone.parse"], "1-800-555-0199"),
            await ctx.tool(tools["us.phone.format"], "2025550123", international=True),
            await ctx.tool(tools["us.postal.validate"], "123456789"),
            await ctx.tool(tools["us.routing.validate"], "123456780"),
        ]

    social, found, hidden, checked, parsed, formatted, postal, routing = app.run(check)
    assert social == {"valid": True, "value": "123-45-6789", "reason": None}
    assert [item["kind"] for item in found] == ["employer"]
    assert hidden == "***-**-6789"
    assert checked["value"] == "(202) 555-0123"
    assert parsed == {"area": "800", "exchange": "555", "line": "0199", "value": "+18005550199"}
    assert formatted == "+1 202-555-0123"
    assert postal == {"valid": True, "value": "12345-6789", "reason": None}
    assert routing == {"valid": True, "value": "123456780", "reason": None}


async def test_tool_functions_describe_themselves() -> None:
    assert _tools.validate_routing.__doc__
    assert await _tools.format_phone("202.555.0123") == "(202) 555-0123"
