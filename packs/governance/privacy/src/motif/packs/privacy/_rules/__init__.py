"""The shape of the privacy rule items; the items themselves live in the year folders."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Effect(StrEnum):
    KEEP = "keep"
    EXPIRE = "expire"


@dataclass(frozen=True)
class Effective:
    """In force from ``start`` through ``end``; ``None`` leaves that side open."""

    start: date | None = None
    end: date | None = None

    def covers(self, day: date) -> bool:
        return (self.start is None or self.start <= day) and (self.end is None or day <= self.end)


@dataclass(frozen=True)
class Principle:
    id: str
    term: str
    source: str
    effective: Effective


@dataclass(frozen=True)
class Rule:
    """``KEEP``: kept at least ``months``; ``EXPIRE``: destroyed or stored apart after unused."""

    id: str
    term: str
    source: str
    effective: Effective
    category: str
    months: int
    effect: Effect
    counted_from: str
