"""Internal rate of return: the rate a period at which cash flows have a net present value of 0.

``irr.calculate([-1000, 300, 400, 500])`` gives 0.08896339, about 8.9% a period. ``flows[0]``
is at t=0, as for ``npv.calculate``; outflows are negative.

The rate is searched for between -0.99 and 1000 (-99% to 100,000% a period): the range is
scanned for a change in the sign of the net present value, then that bracket is halved in
``Decimal`` arithmetic until it is narrower than ``10 ** -(places + 2)``. The rate is then
rounded to ``places`` decimals (default 8) with ROUND_HALF_UP, so it is within
``10 ** -places`` of a true root. Flows whose signs change more than once can have several
rates; the lowest one the scan brackets is given. ``ValueError`` is raised when the flows are
all of one sign, or when no rate in the range makes the net present value 0.
"""

from collections.abc import Sequence
from decimal import Decimal, localcontext

from motif.packs.finance._checks import PRECISION, require_flows, require_places, rounded
from motif.packs.finance._discount import discounted

MODULE = "packs/finance/irr.py"
DEFAULT_PLACES = 8
# Rates where the net present value is looked at for a change of sign, lowest first.
GRID = tuple(
    Decimal(rate)
    for rate in (
        "-0.99",
        "-0.9",
        "-0.75",
        "-0.5",
        "-0.25",
        "0",
        "0.05",
        "0.1",
        "0.2",
        "0.35",
        "0.5",
        "0.75",
        "1",
        "2",
        "5",
        "10",
        "100",
        "1000",
    )
)


def _sign(value: Decimal) -> int:
    return (value > 0) - (value < 0)


def _bracket(flows: Sequence[Decimal]) -> tuple[Decimal, Decimal] | Decimal:
    low = GRID[0]
    below = _sign(discounted(low, flows))
    for high in GRID:
        above = _sign(discounted(high, flows))
        if above == 0:
            return high
        if above != below:
            return low, high
        low = high
    raise ValueError(
        f"{MODULE}: flows: no rate from {GRID[0]} to {GRID[-1]} makes the net present value 0"
    )


def calculate(flows: Sequence[Decimal | int | str], *, places: int = DEFAULT_PLACES) -> Decimal:
    """The rate a period at which ``flows`` have a net present value of 0."""
    amounts = require_flows(MODULE, flows)
    digits = require_places(MODULE, places)
    if not any(flow > 0 for flow in amounts) or not any(flow < 0 for flow in amounts):
        raise ValueError(f"{MODULE}: flows: need both an inflow and an outflow")
    found = _bracket(amounts)
    if isinstance(found, Decimal):
        return rounded(found, digits)
    low, high = found
    below = _sign(discounted(low, amounts))
    tolerance = Decimal(1).scaleb(-(digits + 2))
    with localcontext(prec=PRECISION):
        while high - low > tolerance:
            middle = (low + high) / 2
            value = _sign(discounted(middle, amounts))
            if value == 0:
                return rounded(middle, digits)
            if value == below:
                low = middle
            else:
                high = middle
    return rounded((low + high) / 2, digits)


__all__ = ["DEFAULT_PLACES", "calculate"]
