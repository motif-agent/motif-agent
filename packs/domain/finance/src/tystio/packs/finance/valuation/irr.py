"""The lowest rate in [-0.99, 1000] where the value changes sign, on a 0.2% grid, or ValueError."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext

from tystio.packs.finance._common import (
    PRECISION,
    arithmetic,
    require_flows,
    require_places,
    rounded,
)

MODULE = "packs/finance/valuation/irr.py"
DEFAULT_PLACES = 8
LOWEST = Decimal("-0.99")
HIGHEST = Decimal("1000")
STEP = Decimal("1.002")
GRID_PLACES = Decimal("1E-12")


def _grid() -> tuple[Decimal, ...]:
    points: list[Decimal] = []
    factor = 1 + LOWEST
    with localcontext(prec=PRECISION):
        while factor < 1 + HIGHEST:
            points.append(factor - 1)
            factor = (factor * STEP).quantize(GRID_PLACES)
    return (*points, HIGHEST)


GRID = _grid()


def _sign(rate: Decimal, flows: Sequence[Decimal]) -> int:
    factor = 1 / (1 + rate)
    value = Decimal(0)
    for flow in reversed(flows):
        value = value * factor + flow
    return (value > 0) - (value < 0)


@dataclass(frozen=True)
class _Bracket:
    low: Decimal
    high: Decimal
    below: int


def _bracket(flows: Sequence[Decimal]) -> _Bracket:
    low, below = GRID[0], _sign(GRID[0], flows)
    for high in GRID:
        if _sign(high, flows) != below:
            return _Bracket(low, high, below)
        low = high
    raise ValueError(
        f"{MODULE}: flows: no rate from {LOWEST} to {HIGHEST} makes the net present value 0"
    )


def _bisected(flows: Sequence[Decimal], digits: int) -> Decimal:
    bracket = _bracket(flows)
    low, high, below = bracket.low, bracket.high, bracket.below
    tolerance = Decimal(1).scaleb(-(digits + 2))
    while high - low > tolerance:
        middle = (low + high) / 2
        if _sign(middle, flows) == below:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def calculate(flows: Sequence[Decimal | int | str], *, places: int = DEFAULT_PLACES) -> Decimal:
    """Steps of 0.2% in ``1 + rate``; a root it only touches, or two in one step, is missed."""
    amounts = require_flows(MODULE, flows)
    digits = require_places(MODULE, places)
    if not any(flow > 0 for flow in amounts) or not any(flow < 0 for flow in amounts):
        raise ValueError(f"{MODULE}: flows: need both an inflow and an outflow")
    with arithmetic(MODULE, "flows"):
        return rounded(_bisected(amounts, digits), digits)


__all__ = ["DEFAULT_PLACES", "calculate"]
