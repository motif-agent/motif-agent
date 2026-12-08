"""Discounting shared by ``npv`` and ``irr``."""

from collections.abc import Sequence
from decimal import Decimal, localcontext

from motif.packs.finance._checks import PRECISION


def discounted(rate: Decimal, flows: Sequence[Decimal]) -> Decimal:
    """The sum of ``flows[t] / (1 + rate) ** t``, unrounded. ``rate`` must be above -1."""
    with localcontext(prec=PRECISION):
        factor = 1 + rate
        return sum((flow / factor**t for t, flow in enumerate(flows)), Decimal(0))
