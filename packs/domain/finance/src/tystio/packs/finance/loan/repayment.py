"""A summary of ``schedule.generate``: the first and last payments and the totals."""

from dataclasses import dataclass
from decimal import Decimal

from tystio.packs.finance.loan import schedule
from tystio.packs.finance.loan.schedule import Method

MODULE = "packs/finance/loan/repayment.py"


@dataclass(frozen=True)
class Repayment:
    method: Method
    principal: Decimal
    annual_rate: Decimal
    months: int
    payment: Decimal
    last_payment: Decimal
    total_payment: Decimal
    total_interest: Decimal


def calculate(
    principal: Decimal | int | str,
    annual_rate: Decimal | int | str,
    months: int,
    *,
    method: Method = "annuity",
    places: int = 2,
) -> Repayment:
    plan = schedule._planned(MODULE, principal, annual_rate, months, method=method, places=places)
    return Repayment(
        plan.method,
        plan.principal,
        plan.annual_rate,
        plan.months,
        plan.rows[0].payment,
        plan.rows[-1].payment,
        plan.total_payment,
        plan.total_interest,
    )


__all__ = ["Repayment", "calculate"]
