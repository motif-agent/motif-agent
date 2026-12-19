"""Currency transaction reports: cash paid or received by one customer in one business day."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, Inexact, localcontext
from enum import StrEnum
from unicodedata import category, normalize

from tystio.agent.contracts import Money
from tystio.packs.antimoneylaundering._checks import (
    MAX_DIGITS,
    require_date,
    require_money,
    require_text,
)
from tystio.packs.antimoneylaundering._rules import Exclusion, Threshold
from tystio.packs.antimoneylaundering._rules.y2026 import currency as rules

MODULE = "packs/antimoneylaundering/currency.py"
MAX_TRANSACTIONS = 10000
INVISIBLE = frozenset({"Cc", "Cf"})
SUM_PRECISION = 2 * MAX_DIGITS + 8


class Direction(StrEnum):
    PAID = "paid"
    RECEIVED = "received"


@dataclass(frozen=True)
class CashTransaction:
    """``customer`` keys the real-name number; ``day`` is the business day the cash moved on."""

    customer: str
    day: date
    direction: Direction
    amount: Money

    def __post_init__(self) -> None:
        object.__setattr__(self, "customer", require_customer(MODULE, self.customer))
        object.__setattr__(self, "day", require_date(MODULE, "day", self.day))
        object.__setattr__(self, "direction", require_direction(MODULE, self.direction))
        object.__setattr__(self, "amount", require_money(MODULE, "amount", self.amount))


def require_customer(module: str, value: object) -> str:
    """NFKC with runs of white space made one space; other control or format characters refused."""
    # Why: one person under one real name is one customer, so "A" and "A " must not be
    # summed apart; an invisible character could hide a second person or the same one.
    text = normalize("NFKC", require_text(module, "customer", value))
    if any(category(c) in INVISIBLE and c not in "\t\n\r" for c in text):
        raise ValueError(f"{module}: customer: must not hold control or invisible characters")
    return require_text(module, "customer", " ".join(text.split()))


def require_direction(module: str, value: object) -> Direction:
    if not isinstance(value, str) or value not in tuple(Direction):
        raise ValueError(f"{module}: direction: must be one of {[d.value for d in Direction]}")
    return Direction(value)


@dataclass(frozen=True)
class Total:
    """``report`` at the threshold; ``due`` is then ``day`` plus the days, the day not counted."""

    customer: str
    day: date
    direction: Direction
    amount: Money
    count: int
    report: bool
    due: date | None
    applied: tuple[str, ...]


@dataclass(frozen=True)
class Excluded:
    """Cash left out of every total; ``reason`` is the id of the exclusion rule."""

    transaction: CashTransaction
    reason: str


@dataclass(frozen=True)
class CurrencyReport:
    """``totals`` are sorted by day, customer and direction; paid and received are not netted."""

    transactions: tuple[CashTransaction, ...]
    totals: tuple[Total, ...]
    excluded: tuple[Excluded, ...]
    report: bool
    applied: tuple[str, ...]
    sources: tuple[str, ...]


def require_transactions(module: str, value: object) -> tuple[CashTransaction, ...]:
    if isinstance(value, str | bytes | Mapping) or not isinstance(value, Sequence):
        raise ValueError(f"{module}: transactions: must be a list of cash transactions")
    if len(value) > MAX_TRANSACTIONS:
        raise ValueError(f"{module}: transactions: must be at most {MAX_TRANSACTIONS}")
    return tuple(_transaction(module, index, item) for index, item in enumerate(value))


def _transaction(module: str, index: int, item: object) -> CashTransaction:
    if isinstance(item, CashTransaction):
        return item
    if not isinstance(item, Mapping):
        raise ValueError(f"{module}: transactions[{index}]: must be a cash transaction or object")
    try:
        return CashTransaction(
            require_customer(MODULE, item.get("customer")),
            require_date(MODULE, "day", item.get("day")),
            require_direction(MODULE, item.get("direction")),
            require_money(MODULE, "amount", item.get("amount")),
        )
    except ValueError as error:
        raise ValueError(f"{module}: transactions[{index}]: {error}") from None


def _threshold(day: date) -> Threshold:
    for rule in rules.RULES:
        if rule.effective.covers(day):
            return rule
    raise ValueError(f"{MODULE}: day: thresholds are recorded from {rules.COVERED_FROM}, not {day}")


def _exclusion(item: CashTransaction) -> Exclusion | None:
    """Cash in a currency other than the threshold's is foreign currency, which is not counted."""
    same = item.amount.currency == _threshold(item.day).amount.currency
    return None if same else rules.FOREIGN_CURRENCY


def _total(key: tuple[date, str, Direction], items: list[CashTransaction]) -> Total:
    day, customer, direction = key
    rule = _threshold(day)
    limit = rule.amount
    with localcontext(prec=SUM_PRECISION) as context:
        context.traps[Inexact] = True
        try:
            summed = sum((item.amount.amount for item in items), Decimal(0))
        except Inexact:
            raise ValueError(
                f"{MODULE}: amount: the cash of {customer} on {day} cannot be summed exactly"
            ) from None
    report = summed >= limit.amount
    due = day + timedelta(days=rule.days) if report else None
    return Total(
        customer,
        day,
        direction,
        Money(summed, limit.currency),
        len(items),
        report,
        due,
        (rule.id,),
    )


def evaluate(transactions: Sequence[CashTransaction | Mapping[str, object]]) -> CurrencyReport:
    """Exempt counterparties are the caller's to leave out; foreign currency cash is excluded."""
    read = require_transactions(MODULE, transactions)
    groups: dict[tuple[date, str, Direction], list[CashTransaction]] = {}
    excluded: list[Excluded] = []
    for item in read:
        if (exclusion := _exclusion(item)) is not None:
            excluded.append(Excluded(item, exclusion.id))
            continue
        groups.setdefault((item.day, item.customer, item.direction), []).append(item)
    order = tuple(Direction)
    totals = tuple(
        _total(key, groups[key])
        for key in sorted(groups, key=lambda k: (k[0], k[1], order.index(k[2])))
    )
    used: list[Threshold | Exclusion] = [
        *(rule for rule in rules.RULES if any(rule.id in total.applied for total in totals)),
        *([rules.FOREIGN_CURRENCY] if excluded else []),
    ]
    return CurrencyReport(
        read,
        totals,
        tuple(excluded),
        any(total.report for total in totals),
        tuple(rule.id for rule in used),
        tuple(rule.source for rule in used),
    )


__all__ = ["CashTransaction", "CurrencyReport", "Direction", "Excluded", "Total", "evaluate"]
