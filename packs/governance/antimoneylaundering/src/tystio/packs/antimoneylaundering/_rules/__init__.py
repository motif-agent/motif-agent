"""The shape of the anti-money laundering rule items; the items live in the year folders."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from tystio.agent.contracts import Money


class Deadline(StrEnum):
    WITHOUT_DELAY = "without_delay"


@dataclass(frozen=True)
class Effective:
    """In force from ``start`` through ``end``; ``None`` leaves that side open."""

    start: date | None = None
    end: date | None = None

    def covers(self, day: date) -> bool:
        return (self.start is None or self.start <= day) and (self.end is None or day <= self.end)


@dataclass(frozen=True)
class Threshold:
    """An amount at or above which a report is owed within ``days`` after the transaction day."""

    id: str
    term: str
    source: str
    effective: Effective
    amount: Money
    days: int


@dataclass(frozen=True)
class Exclusion:
    """Cash the law leaves out of the total, such as foreign currency."""

    id: str
    term: str
    source: str
    effective: Effective


@dataclass(frozen=True)
class Trigger:
    """Due diligence for ``kind`` at or above ``amount``; ``None`` means at any amount."""

    id: str
    term: str
    source: str
    effective: Effective
    kind: str
    amount: Money | None


@dataclass(frozen=True)
class Ground:
    """A reason the law gives for reporting a transaction, with the reporting deadline."""

    id: str
    term: str
    source: str
    effective: Effective
    deadline: Deadline
