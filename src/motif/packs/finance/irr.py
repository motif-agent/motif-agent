"""Bisected in [-0.99, 1000] to ``10 ** -places``; the lowest root, or ValueError."""

from collections.abc import Sequence
from decimal import Decimal, localcontext

from motif.packs.finance._checks import PRECISION, require_flows, require_places, rounded
from motif.packs.finance._discount import discounted

MODULE = "packs/finance/irr.py"
DEFAULT_PLACES = 8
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
