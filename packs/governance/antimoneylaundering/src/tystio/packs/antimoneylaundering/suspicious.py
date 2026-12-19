"""Suspicious transaction reports: the caller judges the grounds; there is no amount threshold."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from tystio.packs.antimoneylaundering._checks import require_date
from tystio.packs.antimoneylaundering._rules import Deadline
from tystio.packs.antimoneylaundering._rules.y2026 import suspicious as rules

MODULE = "packs/antimoneylaundering/suspicious.py"
MAX_REASON = 2000
GROUNDS: tuple[str, ...] = tuple(rule.id for rule in rules.RULES)
STRICTNESS: tuple[Deadline, ...] = tuple(Deadline)


@dataclass(frozen=True)
class Suspicion:
    """``deadline`` is the strictest among the grounds, ``None`` when nothing is reported."""

    on: date
    grounds: Mapping[str, str]
    report: bool
    deadline: Deadline | None
    applied: tuple[str, ...]
    sources: tuple[str, ...]


def _reason(ground: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{MODULE}: grounds.{ground}: must state the reason as text")
    if len(value) > MAX_REASON:
        raise ValueError(f"{MODULE}: grounds.{ground}: must be at most {MAX_REASON} characters")
    return value


def evaluate(grounds: Mapping[str, str], on: date | str) -> Suspicion:
    """``grounds`` maps ids in ``GROUNDS`` to the caller's reasons; any ground means a report."""
    day = require_date(MODULE, "on", on)
    if day < rules.COVERED_FROM:
        raise ValueError(f"{MODULE}: on: rules are recorded from {rules.COVERED_FROM}, not {day}")
    if not isinstance(grounds, Mapping):
        raise ValueError(f"{MODULE}: grounds: must map ground ids to reasons")
    in_force = [rule for rule in rules.RULES if rule.effective.covers(day)]
    known = [rule.id for rule in in_force]
    for ground in grounds:
        if ground not in known:
            raise ValueError(f"{MODULE}: grounds: {ground!r} must be one of {known} on {day}")
    reasons = MappingProxyType({key: _reason(key, value) for key, value in grounds.items()})
    used = [rule for rule in in_force if rule.id in reasons]
    deadline = min((rule.deadline for rule in used), key=STRICTNESS.index, default=None)
    return Suspicion(
        day,
        reasons,
        bool(used),
        deadline,
        tuple(rule.id for rule in used),
        tuple(rule.source for rule in used),
    )


__all__ = ["GROUNDS", "Suspicion", "evaluate"]
