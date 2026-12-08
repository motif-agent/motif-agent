"""What a loan costs each month and in total, by repayment method.

``repayment.calculate(Decimal("100000000"), Decimal("0.05"), 12)`` gives the monthly payment of
a 100,000,000 loan at 5% a year over twelve months, repaid in equal payments (원리금균등):
8,560,748.18. The figures are those of ``schedule.generate`` with the same arguments, so they
follow its rules for rounding (``places``, ROUND_HALF_UP) and for the last month.

- ``payment``: the first month's payment. For ``annuity`` this is the level payment; for
  ``principal`` (원금균등) the largest payment; for ``bullet`` (만기일시) the monthly interest.
- ``last_payment``: the last month's payment, which repays what is left.
- ``total_payment`` and ``total_interest``: sums over the whole schedule.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from motif.packs.finance import schedule
from motif.packs.finance.schedule import Method

MODULE = "packs/finance/repayment.py"


@dataclass(frozen=True)
class Repayment:
    """A summary of a loan's schedule: its first and last payments and its totals."""

    method: Method
    principal: Decimal
    annual_rate: Decimal
    months: int
    payment: Decimal
    last_payment: Decimal
    total_payment: Decimal
    total_interest: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "principal": str(self.principal),
            "annual_rate": str(self.annual_rate),
            "months": self.months,
            "payment": str(self.payment),
            "last_payment": str(self.last_payment),
            "total_payment": str(self.total_payment),
            "total_interest": str(self.total_interest),
        }


def calculate(
    principal: Decimal | int | str,
    annual_rate: Decimal | int | str,
    months: int,
    *,
    method: Method = "annuity",
    places: int = 2,
) -> Repayment:
    """The payments of a loan of ``principal`` at ``annual_rate`` over ``months`` months."""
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
