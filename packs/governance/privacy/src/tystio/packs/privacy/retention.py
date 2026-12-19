"""Whether personal information must be kept, may be kept or must be destroyed on a given day."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from types import MappingProxyType

from tystio.packs.privacy._checks import period_end, require_date
from tystio.packs.privacy._rules import Effect, Principle, Rule
from tystio.packs.privacy._rules.y2026 import retention as rules

MODULE = "packs/privacy/retention.py"
MAX_CATEGORIES = 16
CATEGORIES: tuple[str, ...] = tuple(dict.fromkeys(rule.category for rule in rules.RULES))


class Obligation(StrEnum):
    RETAIN = "retain"
    DESTROY = "destroy"
    DESTROY_OR_SEPARATE = "destroy_or_separate"
    MAY_RETAIN = "may_retain"


@dataclass(frozen=True)
class Retention:
    """``until``: the last day the data must, could or may be kept (``None``: no rule ends it)."""

    starts: Mapping[str, date]
    on: date
    purpose_ended: date | None
    obligation: Obligation
    until: date | None
    applied: tuple[str, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class _Reading:
    rule: Rule
    until: date


@dataclass(frozen=True)
class _Judgment:
    obligation: Obligation
    until: date | None
    principles: tuple[Principle, ...]


def require_starts(module: str, value: object, on: date) -> Mapping[str, date]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{module}: starts: must map record categories to dates")
    if len(value) > MAX_CATEGORIES:
        raise ValueError(f"{module}: starts: must have at most {MAX_CATEGORIES} categories")
    starts: dict[str, date] = {}
    for category, start in value.items():
        if category not in CATEGORIES:
            raise ValueError(f"{module}: starts: {category!r} must be one of {list(CATEGORIES)}")
        day = require_date(module, f"starts.{category}", start)
        if day > on:
            raise ValueError(f"{module}: starts.{category}: {day} is after on {on}")
        starts[category] = day
    return MappingProxyType(starts)


def _judged(readings: list[_Reading], on: date, ended: date | None) -> _Judgment:
    keeping = [r.until for r in readings if r.rule.effect is Effect.KEEP and on <= r.until]
    expired = [r.until for r in readings if r.rule.effect is Effect.KEEP and on > r.until]
    lapsed = [r.until for r in readings if r.rule.effect is Effect.EXPIRE and on > r.until]
    pending = [r.until for r in readings if r.rule.effect is Effect.EXPIRE and on <= r.until]
    purpose_over = ended is not None and on > ended
    counted = (rules.COUNTING,) if readings else ()
    if keeping:
        kept = (rules.SEPARATION,) if purpose_over or lapsed else ()
        return _Judgment(Obligation.RETAIN, max(keeping), counted + kept)
    if purpose_over and ended is not None:
        return _Judgment(
            Obligation.DESTROY, max([*expired, *lapsed, ended]), counted + (rules.PURPOSE,)
        )
    if lapsed:
        # Why: the former inactive account rule let the data be destroyed or stored apart.
        return _Judgment(Obligation.DESTROY_OR_SEPARATE, max([*expired, *lapsed]), counted)
    return _Judgment(Obligation.MAY_RETAIN, min(pending) if pending else None, counted)


def evaluate(
    starts: Mapping[str, date | str],
    on: date | str,
    *,
    purpose_ended: date | str | None = None,
) -> Retention:
    """Rules in force on ``on`` apply; each period runs from the day after its start."""
    day = require_date(MODULE, "on", on)
    if day < rules.COVERED_FROM:
        raise ValueError(f"{MODULE}: on: rules are recorded from {rules.COVERED_FROM}, not {day}")
    held = require_starts(MODULE, starts, day)
    ended = None if purpose_ended is None else require_date(MODULE, "purpose_ended", purpose_ended)
    readings = [
        _Reading(rule, period_end(held[rule.category], rule.months))
        for rule in rules.RULES
        if rule.category in held and rule.effective.covers(day)
    ]
    judgment = _judged(readings, day, ended)
    used: tuple[Rule | Principle, ...] = (*(r.rule for r in readings), *judgment.principles)
    return Retention(
        held,
        day,
        ended,
        judgment.obligation,
        judgment.until,
        tuple(item.id for item in used),
        tuple(item.source for item in used),
    )


__all__ = ["CATEGORIES", "Obligation", "Retention", "evaluate"]
