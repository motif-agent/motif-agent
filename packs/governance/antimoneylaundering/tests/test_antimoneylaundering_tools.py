from typing import Any

from motif.agent import App
from motif.agent.packkit import Context
from motif.packs import antimoneylaundering
from motif.packs.antimoneylaundering import _tools, pack


def test_the_pack_declares_its_metadata_and_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "antimoneylaundering",
        "governance",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "antimoneylaundering.currency.evaluate",
        "antimoneylaundering.suspicious.evaluate",
        "antimoneylaundering.diligence.evaluate",
    }
    assert set(antimoneylaundering.__all__) == {
        "CurrencyVerifier",
        "currency",
        "diligence",
        "pack",
        "suspicious",
        "verifiers",
    }


def test_agents_call_the_pack_tools() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }
    deposit = {
        "customer": "A",
        "day": "2026-12-01",
        "direction": "received",
        "amount": {"amount": "10000000", "currency": "KRW"},
    }

    @app.agent
    async def screen(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(tools["antimoneylaundering.currency.evaluate"], [deposit]),
            await ctx.tool(
                tools["antimoneylaundering.suspicious.evaluate"],
                {"laundering_suspected": "repeated deposits just under the threshold"},
                "2026-12-10",
            ),
            await ctx.tool(
                tools["antimoneylaundering.diligence.evaluate"],
                "wire_transfer",
                "2026-12-10",
                amount={"amount": "1000000", "currency": "KRW"},
            ),
        ]

    cash, suspicion, diligence = app.run(screen)
    assert cash["totals"] == [
        {
            "customer": "A",
            "day": "2026-12-01",
            "direction": "received",
            "amount": {"amount": "10000000", "currency": "KRW"},
            "count": 1,
            "report": True,
            "due": "2026-12-31",
            "applied": ["cash_threshold"],
        }
    ]
    assert cash["excluded"] == []
    assert (suspicion["report"], suspicion["deadline"]) == (True, "without_delay")
    assert (diligence["required"], diligence["threshold"]) == (
        True,
        {"amount": "1000000", "currency": "KRW"},
    )


async def test_tool_functions_describe_themselves() -> None:
    for tool in (_tools.evaluate_currency, _tools.evaluate_suspicious, _tools.evaluate_diligence):
        assert "not legal advice" in " ".join((tool.__doc__ or "").split())
    assert "not legal advice" in (antimoneylaundering.__doc__ or "")
    described = " ".join((_tools.evaluate_currency.__doc__ or "").split())
    for phrase in ("real-name number", "plus 30 days", "not converted to KRW", "excluded"):
        assert phrase in described
    dollars = {
        "customer": "A",
        "day": "2026-12-01",
        "direction": "paid",
        "amount": {"amount": "20000", "currency": "USD"},
    }
    excluded = (await _tools.evaluate_currency([dollars]))["excluded"]
    assert excluded == [{"transaction": dollars, "reason": "foreign_currency_cash"}]
    assert (await _tools.evaluate_currency([]))["report"] is False
    assert (await _tools.evaluate_suspicious({}, "2026-12-10"))["deadline"] is None
    assert (await _tools.evaluate_diligence("account_opening", "2026-12-10"))["required"] is True
