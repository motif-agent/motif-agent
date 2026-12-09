"""A summary of ``schedule.generate``: the first and last payments and the totals."""

from dataclasses import dataclass
from decimal import Decimal

from motif.packs.finance.loan import schedule
from motif.packs.finance.loan.schedule import Method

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
    try:
        plan = schedule.generate(principal, annual_rate, months, method=method, places=places)
    except ValueError as error:
        raise ValueError(str(error).replace(schedule.MODULE, MODULE, 1)) from None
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
