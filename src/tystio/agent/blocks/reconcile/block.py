from collections.abc import Mapping, Sequence

from tystio.agent.blocks.common import string_tuple
from tystio.agent.blocks.reconcile.service import (
    Number,
    Reconciliation,
    Record,
    keys_of,
    reconciled,
    tolerances_of,
)
from tystio.agent.sdk import Context, block

MODULE = "blocks/reconcile/block.py"


@block(role="reconcile", description="Match two record sets by key and list every difference")
async def reconcile(
    ctx: Context,
    left: Sequence[Record],
    right: Sequence[Record],
    *,
    key: str | Sequence[str],
    fields: Sequence[str] | None = None,
    tolerance: Mapping[str, Number] | None = None,
) -> Reconciliation:
    names = keys_of(MODULE, key)
    if fields is not None:
        fields = string_tuple(MODULE, "fields", fields)
    if fields is not None and set(fields) & set(names):
        raise ValueError(f"{MODULE}: fields: must not repeat a key field")
    result = reconciled(left, right, names, fields, tolerances=tolerances_of(MODULE, tolerance))
    ctx.annotate("reconciled", "consistent" if result.consistent else "differences")
    return result
