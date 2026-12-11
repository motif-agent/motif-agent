from typing import Any

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs import privacy
from motif.packs.privacy import _tools, pack


def test_the_pack_declares_its_metadata_and_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "privacy",
        "governance",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {"privacy.retention.evaluate"}
    assert set(privacy.__all__) == {"RetentionVerifier", "pack", "retention", "verifiers"}


def test_agents_call_the_retention_tool() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    (tool,) = (d.registered for d in pack.declarations.tools)

    @app.agent
    async def judge(ctx: Context) -> Any:
        return await ctx.tool(
            tool, {"contract": "2021-03-15"}, "2026-12-10", purpose_ended="2021-03-20"
        )

    assert app.run(judge) == {
        "starts": {"contract": "2021-03-15"},
        "on": "2026-12-10",
        "purpose_ended": "2021-03-20",
        "obligation": "destroy",
        "until": "2026-03-15",
        "applied": ["ecommerce_contract", "civil_period", "purpose_achieved"],
        "sources": [
            "전자상거래법 제6조제1항·제3항, 같은 법 시행령 제6조제1항제2호",
            "민법 제155조, 제157조, 제160조",
            "개인정보 보호법 제21조제1항 본문",
        ],
    }


async def test_the_tool_describes_itself_and_keeps_an_open_purpose() -> None:
    description = _tools.evaluate_retention.__doc__
    assert description
    assert "not legal advice" in " ".join(description.split())
    assert "bind only such operators" in " ".join(description.split())
    assert "destroy_or_separate" in description
    assert "not legal advice" in (privacy.__doc__ or "")
    result = await _tools.evaluate_retention({"internet_log": "2026-11-30"}, "2026-12-10")
    assert (result["obligation"], result["until"], result["purpose_ended"]) == (
        "retain",
        "2027-02-28",
        None,
    )
