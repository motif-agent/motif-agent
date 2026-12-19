"""Net present value of cash flows, one per period from t=0, at a rate a period."""

from collections.abc import Sequence
from decimal import Decimal

from tystio.packs.finance._common import (
    arithmetic,
    discounted,
    require_amount,
    require_flows,
    require_places,
    rounded,
)

MODULE = "packs/finance/valuation/npv.py"


def calculate(
    rate: Decimal | int | str,
    flows: Sequence[Decimal | int | str],
    *,
    places: int = 2,
) -> Decimal:
    """``flows[0]`` is at t=0 and ``flows[t]`` is divided by ``(1 + rate) ** t``."""
    discount = require_amount(MODULE, "rate", rate)
    if discount <= -1:
        raise ValueError(f"{MODULE}: rate: must be greater than -1")
    amounts = require_flows(MODULE, flows)
    digits = require_places(MODULE, places)
    with arithmetic(MODULE, "flows"):
        return rounded(discounted(discount, amounts), digits)


__all__ = ["calculate"]
