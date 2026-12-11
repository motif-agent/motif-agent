from typing import Any

from motif.agent import App
from motif.agent.blocks import pii
from motif.agent.packkit import Context
from motif.packs.kr import _tools, pack, patterns


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.locales, pack.languages) == (
        "kr",
        "locale",
        ("KR",),
        ("ko",),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "kr.identifier.validate",
        "kr.identifier.detect",
        "kr.phone.validate",
        "kr.phone.normalize",
    }


def test_korean_patterns_extend_the_standard_ones() -> None:
    assert set(pii.DEFAULT_PATTERNS) < set(patterns.PATTERNS)
    assert set(patterns.PATTERNS) == set(pii.DEFAULT_PATTERNS) | set(patterns.KOREAN_PATTERNS)
    assert set(patterns.KOREAN_PATTERNS) == {
        "mobile_phone",
        "resident_number",
        "landline_phone",
        "business_number",
        "corporate_number",
        "passport_number",
        "driver_license",
    }


def test_an_app_masks_korean_numbers_with_the_pack_patterns() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    text = (
        "사업자 124-81-00998 법인 130111-0006246 여권 M123A4567 면허 11-12-345678-90 "
        "주민 900101-1234567 전화 010-1234-5678"
    )

    @app.agent
    async def hide(ctx: Context) -> Any:
        return await pii.mask(ctx, text, patterns=patterns.PATTERNS)

    masked = app.run(hide)
    assert masked.text == (
        "사업자 [business_number] 법인 [corporate_number] 여권 [passport_number] "
        "면허 [driver_license] 주민 [resident_number] 전화 [mobile_phone]"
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
            await ctx.tool(tools["kr.identifier.validate"], "1248100998", "business"),
            await ctx.tool(tools["kr.identifier.detect"], "법인 130111-0006246"),
            await ctx.tool(tools["kr.phone.validate"], "+82 10 1234 5678"),
            await ctx.tool(tools["kr.phone.normalize"], "0212345678"),
        ]

    business, found, checked, normalized = app.run(check)
    assert business == {"valid": True, "value": "124-81-00998", "reason": None}
    assert [item["kind"] for item in found] == ["corporate"]
    assert checked["value"] == "010-1234-5678"
    assert normalized == "02-1234-5678"


async def test_tool_functions_describe_themselves() -> None:
    assert _tools.validate_identifier.__doc__
    assert await _tools.normalize_phone("1588 1234") == "1588-1234"
