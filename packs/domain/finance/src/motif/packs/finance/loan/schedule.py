"""Interest ``balance * annual_rate / 12`` rounded half up; the last row clears the balance."""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any, Literal, cast, get_args

from motif.packs.finance._common import (
    MONTHS_PER_YEAR,
    PRECISION,
    require_choice,
    require_months,
    require_places,
    require_principal,
    require_rate,
    rounded,
)

MODULE = "packs/finance/loan/schedule.py"
Method = Literal["annuity", "principal", "bullet"]
METHODS: tuple[str, ...] = get_args(Method)


@dataclass(frozen=True)
class Installment:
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


def _level(principal: Decimal, yearly: Decimal, months: int, places: int) -> Decimal:
    if yearly == 0:
        return rounded(principal / months, places)
    with localcontext(prec=PRECISION + PRECISION - yearly.adjusted()):
        rate = yearly / MONTHS_PER_YEAR
        level = principal * rate / (1 - (1 + rate) ** -months)
    return rounded(level, places)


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
        payment = _level(loan, yearly, count, digits)
        step = rounded(loan / count, digits)
        balance = loan
        for period in range(1, count + 1):
            interest = rounded(balance * yearly / MONTHS_PER_YEAR, digits)
            if period == count:
                part = balance
            else:
                part = min(_part(chosen, payment, interest, step), balance)
            balance -= part
            rows.append(Installment(period, interest + part, interest, part, balance))
    return Schedule(chosen, loan, yearly, count, digits, tuple(rows))


__all__ = ["METHODS", "Installment", "Method", "Schedule", "generate"]
