from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal

from tystio.agent.contracts import Money

PRECISION = 50

type Mismatch = Literal["count_mismatch", "sum_mismatch", "total_mismatch"]


@dataclass(frozen=True)
class Discrepancy:
    """``target`` is the element path, such as ``GrpHdr/CtrlSum`` or ``PmtInf[0]/NbOfTxs``."""

    code: Mismatch
    target: str
    declared: Decimal
    actual: Decimal


def compared(
    target: str, count: int | None, control_sum: Decimal | None, amounts: Sequence[Money]
) -> list[Discrepancy]:
    """The control sum adds the amounts whatever their currencies, as ISO 20022 defines it."""
    found: list[Discrepancy] = []
    if count is not None and count != len(amounts):
        found.append(
            Discrepancy(
                "count_mismatch", f"{target}/NbOfTxs", Decimal(count), Decimal(len(amounts))
            )
        )
    with localcontext(prec=PRECISION):
        actual = sum((amount.amount for amount in amounts), Decimal(0))
    if control_sum is not None and control_sum != actual:
        found.append(Discrepancy("sum_mismatch", f"{target}/CtrlSum", control_sum, actual))
    return found
