"""Net present value of a series of cash flows.

``npv.calculate(Decimal("0.1"), [-1000, 500, 400, 300])`` discounts each flow at 10% a period:
``flows[0]`` is at t=0 and is not discounted, ``flows[t]`` is divided by ``(1 + rate) ** t``.
Outflows are negative; that example gives 10.52. The result is rounded to ``places`` decimals
with ROUND_HALF_UP (default 2).
"""

from collections.abc import Sequence
from decimal import Decimal

from motif.packs.finance._checks import require_amount, require_flows, require_places, rounded
from motif.packs.finance._discount import discounted

MODULE = "packs/finance/npv.py"


def calculate(
    rate: Decimal | int | str,
    flows: Sequence[Decimal | int | str],
    *,
    places: int = 2,
) -> Decimal:
    """The value at t=0 of ``flows``, one per period, discounted at ``rate`` a period."""
    discount = require_amount(MODULE, "rate", rate)
    if discount <= -1:
        raise ValueError(f"{MODULE}: rate: must be greater than -1")
    amounts = require_flows(MODULE, flows)
    digits = require_places(MODULE, places)
    return rounded(discounted(discount, amounts), digits)


__all__ = ["calculate"]
