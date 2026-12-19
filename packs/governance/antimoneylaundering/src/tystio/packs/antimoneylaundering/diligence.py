"""Whether a new account or an occasional transaction calls for customer due diligence."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from tystio.agent.contracts import Money
from tystio.packs.antimoneylaundering._checks import require_date, require_money
from tystio.packs.antimoneylaundering._rules.y2026 import diligence as rules

MODULE = "packs/antimoneylaundering/diligence.py"
KINDS: tuple[str, ...] = tuple(dict.fromkeys(rule.kind for rule in rules.RULES))


@dataclass(frozen=True)
class Diligence:
    """``threshold`` is ``None`` when any amount calls for due diligence."""

    kind: str
    on: date
    amount: Money | None
    required: bool
    threshold: Money | None
    applied: tuple[str, ...]
    sources: tuple[str, ...]


def evaluate(
    kind: str, on: date | str, *, amount: Money | Mapping[str, object] | None = None
) -> Diligence:
    """``amount`` must be in the threshold's currency; suspicion alone is not judged here."""
    day = require_date(MODULE, "on", on)
    if day < rules.COVERED_FROM:
        raise ValueError(f"{MODULE}: on: rules are recorded from {rules.COVERED_FROM}, not {day}")
    triggers = {rule.kind: rule for rule in rules.RULES if rule.effective.covers(day)}
    if not isinstance(kind, str) or kind not in triggers:
        raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {list(triggers)} on {day}")
    rule = triggers[kind]
    given = None if amount is None else require_money(MODULE, "amount", amount)
    limit = rule.amount
    if limit is None:
        required = True
    elif given is None:
        raise ValueError(f"{MODULE}: amount: {kind} needs an amount in {limit.currency}")
    elif given.currency != limit.currency:
        raise ValueError(f"{MODULE}: amount: {kind} is measured in {limit.currency}")
    else:
        required = given.amount >= limit.amount
    return Diligence(kind, day, given, required, limit, (rule.id,), (rule.source,))


__all__ = ["KINDS", "Diligence", "evaluate"]
