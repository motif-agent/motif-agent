"""Simple interest over a date range, with the day count conventions banks use.

``interest.calculate(Decimal("10000000"), Decimal("0.05"), date(2026, 1, 1), date(2026, 7, 1))``
gives the interest on 10,000,000 at 5% a year from 1 January to 1 July. Rates are fractions
(0.05 is 5%). Amounts are ``Decimal``; ints and decimal text are also taken, floats are not.

Conventions:

- ``act365``: actual days / 365 (Actual/365 Fixed, the usual one for Korean loans and deposits).
- ``act360``: actual days / 360 (Actual/360, money markets).
- ``thirty360``: 30/360 US bond basis (ISDA 2006 4.16(f)): a start on the 31st counts as the
  30th, and an end on the 31st counts as the 30th when the start is the 30th or 31st. The
  end-of-February rule of the NASD variant is not applied.

The amount is rounded once, to ``places`` decimals with ROUND_HALF_UP (default 2; use 0 for KRW).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Any, Literal, cast, get_args

from motif.packs.finance._checks import (
    PRECISION,
    require_choice,
    require_date,
    require_places,
    require_principal,
    require_rate,
    rounded,
)

MODULE = "packs/finance/interest.py"
Convention = Literal["act365", "act360", "thirty360"]
CONVENTIONS: tuple[str, ...] = get_args(Convention)
BASES = {"act365": 365, "act360": 360, "thirty360": 360}


@dataclass(frozen=True)
class Interest:
    """Simple interest on ``principal`` at ``rate`` a year from ``start`` to ``end``:
    ``amount = principal * rate * days / basis``, rounded to ``places`` decimals."""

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
    first = min(start.day, 30)
    last = 30 if end.day == 31 and first == 30 else end.day
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + last - first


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
    """Simple interest on ``principal`` at the annual ``rate`` from ``start`` to ``end``."""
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
    with localcontext(prec=PRECISION):
        interest = rounded(amount * yearly * days / basis, digits)
    return Interest(amount, yearly, begins, ends, chosen, days, basis, interest, digits)


__all__ = ["CONVENTIONS", "Convention", "Interest", "calculate"]
