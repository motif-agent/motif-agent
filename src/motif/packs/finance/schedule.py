"""Loan amortization schedules: 원리금균등 (annuity), 원금균등 (equal principal), 만기일시 (bullet).

``schedule.generate(Decimal("100000000"), Decimal("0.05"), 12)`` gives the twelve monthly
rows of a 100,000,000 loan at 5% a year, repaid in equal payments. Each row has the payment,
its interest and principal parts and the balance left after it.

Rules, the same for every method:

- The monthly rate is ``annual_rate / 12``. Each month's interest is the balance before the
  payment times the monthly rate, rounded to ``places`` decimals with ROUND_HALF_UP.
- ``places`` (default 2) is the currency's minor unit: 0 for KRW or JPY, 2 for USD or EUR.
  The principal must not have more decimals than that.
- ``annuity``: one payment, ``P * r / (1 - (1 + r) ** -n)`` rounded, every month; the
  principal part is the payment less the interest.
- ``principal``: the principal ``P / n`` rounded is repaid every month, with that month's
  interest on top, so payments fall over time.
- ``bullet``: only interest is paid each month, and the whole principal with the last payment.
- The last row repays whatever balance is left, so rounding is absorbed there and the balance
  ends at exactly zero. Its payment can differ slightly from the others.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any, Literal, cast, get_args

from motif.packs.finance._checks import (
    PRECISION,
    require_choice,
    require_months,
    require_places,
    require_principal,
    require_rate,
    rounded,
)

MODULE = "packs/finance/schedule.py"
Method = Literal["annuity", "principal", "bullet"]
METHODS: tuple[str, ...] = get_args(Method)


@dataclass(frozen=True)
class Installment:
    """One month of a schedule: ``payment = interest + principal`` and ``balance`` is what is
    owed after the payment."""

    period: int
    payment: Decimal
    interest: Decimal
    principal: Decimal
    balance: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "payment": str(self.payment),
            "interest": str(self.interest),
            "principal": str(self.principal),
            "balance": str(self.balance),
        }


@dataclass(frozen=True)
class Schedule:
    """A loan's monthly repayments, one ``Installment`` per month, the last ending at zero."""

    method: Method
    principal: Decimal
    annual_rate: Decimal
    months: int
    places: int
    rows: tuple[Installment, ...]

    @property
    def total_payment(self) -> Decimal:
        return sum((row.payment for row in self.rows), Decimal(0))

    @property
    def total_interest(self) -> Decimal:
        return sum((row.interest for row in self.rows), Decimal(0))

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "principal": str(self.principal),
            "annual_rate": str(self.annual_rate),
            "months": self.months,
            "places": self.places,
            "rows": [row.to_dict() for row in self.rows],
        }


def _level(principal: Decimal, rate: Decimal, months: int, places: int) -> Decimal:
    if rate == 0:
        return rounded(principal / months, places)
    return rounded(principal * rate / (1 - (1 + rate) ** -months), places)


def _part(method: Method, payment: Decimal, interest: Decimal, step: Decimal) -> Decimal:
    if method == "annuity":
        return payment - interest
    if method == "principal":
        return step
    return Decimal(0)


def generate(
    principal: Decimal | int | str,
    annual_rate: Decimal | int | str,
    months: int,
    *,
    method: Method = "annuity",
    places: int = 2,
) -> Schedule:
    """The monthly repayment schedule of a loan of ``principal`` at ``annual_rate``."""
    loan = require_principal(MODULE, principal)
    yearly = require_rate(MODULE, "annual_rate", annual_rate)
    count = require_months(MODULE, months)
    chosen = cast(Method, require_choice(MODULE, "method", method, METHODS))
    digits = require_places(MODULE, places)
    if rounded(loan, digits) != loan:
        raise ValueError(f"{MODULE}: principal: has more than {digits} decimal places")
    loan = rounded(loan, digits)
    rows: list[Installment] = []
    with localcontext(prec=PRECISION):
        rate = yearly / 12
        payment = _level(loan, rate, count, digits)
        step = rounded(loan / count, digits)
        balance = loan
        for period in range(1, count + 1):
            interest = rounded(balance * rate, digits)
            if period == count:
                part = balance
            else:
                # Rounding up can make a part larger than what is left; never repay more.
                part = min(_part(chosen, payment, interest, step), balance)
            balance -= part
            rows.append(Installment(period, interest + part, interest, part, balance))
    return Schedule(chosen, loan, yearly, count, digits, tuple(rows))


__all__ = ["METHODS", "Installment", "Method", "Schedule", "generate"]
