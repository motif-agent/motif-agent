"""Day counts act365, act360 and thirty360 (ISDA 30/360 bond basis, no NASD February rule)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Literal, cast, get_args

from motif.packs.finance._common import (
    arithmetic,
    require_choice,
    require_date,
    require_places,
    require_principal,
    require_rate,
    rounded,
)

MODULE = "packs/finance/loan/interest.py"
CONVENTION_MONTH_DAYS = 30
CONVENTION_YEAR_DAYS = 360
LONG_MONTH_END = 31
Convention = Literal["act365", "act360", "thirty360"]
CONVENTIONS: tuple[str, ...] = get_args(Convention)
BASES = MappingProxyType({"act365": 365, "act360": 360, "thirty360": 360})


@dataclass(frozen=True)
class Interest:
    """``amount = principal * rate * days / basis``, rounded once to ``places``."""

    principal: Decimal
    rate: Decimal
    start: date
    end: date
    convention: Convention
    days: int
    basis: int
    amount: Decimal
    places: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "principal": str(self.principal),
            "rate": str(self.rate),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "convention": self.convention,
            "days": self.days,
            "basis": self.basis,
            "amount": str(self.amount),
            "places": self.places,
        }


def _thirty360(start: date, end: date) -> int:
    first = min(start.day, CONVENTION_MONTH_DAYS)
    rolled = end.day == LONG_MONTH_END and first == CONVENTION_MONTH_DAYS
    last = CONVENTION_MONTH_DAYS if rolled else end.day
    years, months = end.year - start.year, end.month - start.month
    return CONVENTION_YEAR_DAYS * years + CONVENTION_MONTH_DAYS * months + last - first


def _days(start: date, end: date, convention: Convention) -> int:
    if convention == "thirty360":
        return _thirty360(start, end)
    return (end - start).days


def calculate(
    principal: Decimal | int | str,
    rate: Decimal | int | str,
    start: date | str,
    end: date | str,
    *,
    convention: Convention = "act365",
    places: int = 2,
) -> Interest:
    amount = require_principal(MODULE, principal)
    yearly = require_rate(MODULE, "rate", rate)
    begins = require_date(MODULE, "start", start)
    ends = require_date(MODULE, "end", end)
    if ends < begins:
        raise ValueError(f"{MODULE}: end: {ends} is before start {begins}")
    chosen = cast(Convention, require_choice(MODULE, "convention", convention, CONVENTIONS))
    digits = require_places(MODULE, places)
    days = _days(begins, ends, chosen)
    basis = BASES[chosen]
    with arithmetic(MODULE, "principal"):
        interest = rounded(amount * yearly * days / basis, digits)
    return Interest(amount, yearly, begins, ends, chosen, days, basis, interest, digits)


__all__ = ["CONVENTIONS", "Convention", "Interest", "calculate"]
