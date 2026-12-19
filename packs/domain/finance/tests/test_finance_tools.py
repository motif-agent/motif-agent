from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.sdk import Context
from tystio.packs import finance
from tystio.packs.finance import _tools, pack
from tystio.packs.finance.loan import interest


def test_the_pack_declares_its_metadata_and_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.license, pack.locales, pack.languages) == (
        "finance",
        "domain",
        "Apache-2.0",
        (),
        (),
    )
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "finance.interest.calculate",
        "finance.repayment.calculate",
        "finance.schedule.generate",
        "finance.npv.calculate",
        "finance.irr.calculate",
    }
    assert set(finance.__all__) == {"loan", "pack", "valuation"}
    assert {"InterestVerifier", "RepaymentVerifier"} <= set(finance.loan.__all__)


def test_agents_call_the_pack_tools() -> None:
    app = App.development(audit=None, banner=False, summary=False)
    app.include(pack)
    tools = {
        f"{d.registered.route[1]}.{d.registered.route[2]}": d.registered
        for d in pack.declarations.tools
    }

    @app.agent
    async def lend(ctx: Context) -> list[Any]:
        return [
            await ctx.tool(
                tools["finance.interest.calculate"], "10000000", "0.05", "2026-01-01", "2026-07-01"
            ),
            await ctx.tool(tools["finance.repayment.calculate"], "100000000", "0.05", 12),
            await ctx.tool(
                tools["finance.schedule.generate"],
                "100000000",
                "0.05",
                12,
                method="principal",
                places=0,
            ),
            await ctx.tool(tools["finance.npv.calculate"], "0.1", ["-1000", "500", "400", "300"]),
            await ctx.tool(tools["finance.irr.calculate"], ["-1000", "300", "400", "500"]),
        ]

    earned, payments, plan, value, rate = app.run(lend)
    assert earned["amount"] == "247945.21"
    assert payments["payment"] == "8560748.18"
    assert plan["rows"][0] == {
        "period": 1,
        "payment": "8750000",
        "interest": "416667",
        "principal": "8333333",
        "balance": "91666667",
    }
    assert (value, rate) == ("10.52", "0.08896339")


async def test_tool_functions_describe_themselves() -> None:
    for tool in (
        _tools.calculate_interest,
        _tools.calculate_repayment,
        _tools.generate_schedule,
        _tools.calculate_npv,
        _tools.calculate_irr,
    ):
        assert tool.__doc__
    assert await _tools.calculate_irr(["-1", "2"], places=2) == "1.00"
    assert (
        await _tools.calculate_interest(
            "1000", "0.1", "2026-01-01", "2026-01-31", convention="act360", places=0
        )
    )["amount"] == "8"
    assert (await _tools.calculate_repayment("1200", "0", 12, method="bullet", places=0))[
        "last_payment"
    ] == "1200"
    assert len((await _tools.generate_schedule("1200", "0", 12))["rows"]) == 12
    assert await _tools.calculate_npv("0", ["1", "2"], places=0) == "3"


async def test_tool_inputs_beyond_the_bounds_are_prefixed_value_errors() -> None:
    with pytest.raises(ValueError, match="^packs/finance/valuation/npv.py: rate: must have"):
        await _tools.calculate_npv("1E+500000", ["1", "1", "1"])
    with pytest.raises(ValueError, match=r"^packs/finance/valuation/irr.py: flows\[0\]: must have"):
        await _tools.calculate_irr(["-1e999999", "1"])
    with pytest.raises(ValueError, match="^packs/finance/loan/interest.py: principal: must have"):
        await _tools.calculate_interest("1e999999", "0.05", "2026-01-01", "2026-02-01")


async def test_tiny_and_zero_results_are_fixed_point_text() -> None:
    assert await _tools.calculate_irr(["-100", "100"]) == "0.00000000"
    assert await _tools.calculate_irr(["-100", "100"], places=12) == "0.000000000000"
    assert await _tools.calculate_npv("0", ["0.00000027"], places=8) == "0.00000027"
    assert await _tools.calculate_npv("0", ["-0.000000001"], places=8) == "0.00000000"


def test_day_count_bases_are_read_only() -> None:
    with pytest.raises(TypeError):
        interest.BASES["act366"] = 366  # type: ignore[index]
