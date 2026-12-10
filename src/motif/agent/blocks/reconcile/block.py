from collections.abc import Mapping, Sequence
from decimal import Decimal

from motif.agent.blocks.reconcile.service import (
    Number,
    Reconciliation,
    Record,
    exact_number,
    reconciled,
)
from motif.agent.sdk import Context, block

MODULE = "blocks/reconcile/block.py"


def keys_of(key: str | Sequence[str]) -> tuple[str, ...]:
    names = (key,) if isinstance(key, str) else tuple(key)
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ValueError(f"{MODULE}: key: name at least one field")
    return names


def tolerances_of(tolerance: Mapping[str, Number] | None) -> dict[str, Decimal]:
    exact: dict[str, Decimal] = {}
    for name, value in (tolerance or {}).items():
        number = exact_number(value)
        if number is None or number < 0:
            raise ValueError(f"{MODULE}: tolerance: '{name}' must be a non-negative number")
        exact[name] = number
    return exact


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
    names = keys_of(key)
    if isinstance(fields, str):
        raise ValueError(f"{MODULE}: fields: must be a sequence of field names, not one string")
    if fields is not None and set(fields) & set(names):
        raise ValueError(f"{MODULE}: fields: must not repeat a key field")
    result = reconciled(left, right, names, fields, tolerances_of(tolerance))
    ctx.annotate("reconciled", "consistent" if result.consistent else "differences")
    return result
