from typing import Any

from motif.agent.core.values import json_object
from motif.packs.finance.loan import interest, repayment, schedule
from motif.packs.finance.valuation import irr, npv


async def calculate_interest(
    principal: str,
    rate: str,
    start: str,
    end: str,
    *,
    convention: interest.Convention = "act365",
    places: int = 2,
) -> dict[str, Any]:
    """Simple interest on a principal at an annual rate (0.05 is 5%) between two ISO dates,
    with the act365, act360 or thirty360 day count. Amounts are text."""
    return json_object(
        interest.calculate(principal, rate, start, end, convention=convention, places=places)
    )


async def calculate_repayment(
    principal: str,
    annual_rate: str,
    months: int,
    *,
    method: schedule.Method = "annuity",
    places: int = 2,
) -> dict[str, Any]:
    """A loan's first and last monthly payments and its totals, repaid in equal payments
    (annuity), equal principal (principal) or all at the end (bullet). Amounts are text."""
    return json_object(
        repayment.calculate(principal, annual_rate, months, method=method, places=places)
    )


async def generate_schedule(
    principal: str,
    annual_rate: str,
    months: int,
    *,
    method: schedule.Method = "annuity",
    places: int = 2,
) -> dict[str, Any]:
    """A loan's month-by-month repayment schedule: payment, interest, principal and balance.
    Amounts are text."""
    return json_object(
        schedule.generate(principal, annual_rate, months, method=method, places=places)
    )


async def calculate_npv(rate: str, flows: list[str], *, places: int = 2) -> str:
    """The net present value of cash flows, one per period from t=0, at a rate a period,
    as fixed-point text such as 10.52."""
    return format(npv.calculate(rate, flows, places=places), "f")


async def calculate_irr(flows: list[str], *, places: int = irr.DEFAULT_PLACES) -> str:
    """The rate a period at which cash flows, one per period from t=0, are worth 0 today,
    as fixed-point text such as 0.08896339."""
    return format(irr.calculate(flows, places=places), "f")
