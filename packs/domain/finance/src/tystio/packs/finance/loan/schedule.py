"""Interest ``balance * annual_rate / 12`` rounded half up; the last row clears the balance."""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal, cast, get_args

from tystio.packs.finance._common import (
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


def _planned(
    module: str,
    principal: Decimal | int | str,
    annual_rate: Decimal | int | str,
    months: int,
    *,
    method: Method,
    places: int,
) -> Schedule:
    loan = require_principal(module, principal)
    yearly = require_rate(module, "annual_rate", annual_rate)
    count = require_months(module, months)
    chosen = cast(Method, require_choice(module, "method", method, METHODS))
    digits = require_places(module, places)
    if rounded(loan, digits) != loan:
        raise ValueError(f"{module}: principal: has more than {digits} decimal places")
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


def generate(
    principal: Decimal | int | str,
    annual_rate: Decimal | int | str,
    months: int,
    *,
    method: Method = "annuity",
    places: int = 2,
) -> Schedule:
    return _planned(MODULE, principal, annual_rate, months, method=method, places=places)


__all__ = ["METHODS", "Installment", "Method", "Schedule", "generate"]
