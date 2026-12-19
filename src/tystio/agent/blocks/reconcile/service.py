from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_CEILING,
    ROUND_FLOOR,
    Context,
    Decimal,
    DecimalException,
    Inexact,
)
from typing import Any

from tystio.agent.blocks.common import exact_number

MODULE = "blocks/reconcile/service.py"

MAX_EXACT_DIGITS = 10_000
BOUND_DIGITS = 28

type Record = Mapping[str, Any]
type Number = Decimal | int | str
type Key = tuple[Any, ...]


@dataclass(frozen=True)
class Mismatch:
    key: Key
    field: str
    left: Any
    right: Any


@dataclass(frozen=True)
class Reconciliation:
    matched: tuple[Key, ...]
    mismatched: tuple[Mismatch, ...]
    only_left: tuple[Key, ...]
    only_right: tuple[Key, ...]
    duplicated: tuple[Key, ...]

    @property
    def consistent(self) -> bool:
        return not (self.mismatched or self.only_left or self.only_right or self.duplicated)


def decimal_of(value: Any) -> Decimal | None:
    """A float is read by its shortest repr; None when the value is not a finite number."""
    if isinstance(value, float):
        return exact_number(repr(value))
    return exact_number(value)


def keys_of(module: str, key: str | Sequence[str]) -> tuple[str, ...]:
    names = (key,) if isinstance(key, str) else tuple(key)
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ValueError(f"{module}: key: name at least one field")
    return names


def tolerances_of(module: str, tolerance: Mapping[str, Number] | None) -> dict[str, Decimal]:
    exact: dict[str, Decimal] = {}
    for name, value in (tolerance or {}).items():
        number = exact_number(value)
        if number is None or number < 0:
            raise ValueError(
                f"{module}: tolerance: '{name}' must be a non-negative Decimal, int "
                "or numeric string"
            )
        exact[name] = number
    return exact


def is_comparable_number(value: Any) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def exact_context(digits: int, rounding: str | None = None) -> Context:
    return Context(prec=digits, rounding=rounding, Emax=MAX_EMAX, Emin=MIN_EMIN, traps=[])


def digit_span(*numbers: Decimal) -> int:
    highest = max(number.adjusted() for number in numbers)
    lowest = min(int(number.as_tuple().exponent) for number in numbers)
    return highest - lowest + 2


def within(one: Decimal, other: Decimal, tolerance: Decimal) -> bool:
    """Exact up to ``MAX_EXACT_DIGITS`` digits; past it, a difference too close to call differs."""
    if not tolerance:
        return one == other
    span = digit_span(one, other, tolerance)
    if span <= MAX_EXACT_DIGITS:
        exact = exact_context(span)
        difference = exact.subtract(one, other)
        return not exact.flags[Inexact] and abs(difference) <= tolerance
    lowest = exact_context(BOUND_DIGITS, ROUND_FLOOR).subtract(one, other)
    highest = exact_context(BOUND_DIGITS, ROUND_CEILING).subtract(one, other)
    return -tolerance <= lowest and highest <= tolerance


def agrees(left: Any, right: Any, tolerance: Decimal | None) -> bool:
    if tolerance is not None or (is_comparable_number(left) and is_comparable_number(right)):
        one, other = decimal_of(left), decimal_of(right)
        if one is not None and other is not None:
            try:
                return within(one, other, tolerance or Decimal(0))
            except DecimalException:
                return False
    return type(left) is type(right) and bool(left == right)


def key_of(record: Record, key: Sequence[str], side: str) -> Key:
    missing = [name for name in key if name not in record]
    if missing:
        raise ValueError(f"{MODULE}: {side}: a record has no key field {', '.join(missing)}")
    return tuple(record[name] for name in key)


def indexed(
    records: Sequence[Record], key: Sequence[str], side: str
) -> tuple[dict[Key, Record], set[Key]]:
    found: dict[Key, Record] = {}
    repeated: set[Key] = set()
    for record in records:
        identity = key_of(record, key, side)
        if identity in found:
            repeated.add(identity)
        found.setdefault(identity, record)
    return found, repeated


def field_differences(
    key: Key,
    left: Record,
    right: Record,
    fields: Sequence[str],
    *,
    tolerances: Mapping[str, Decimal],
) -> list[Mismatch]:
    return [
        Mismatch(key, name, left.get(name), right.get(name))
        for name in fields
        if not agrees(left.get(name), right.get(name), tolerances.get(name))
    ]


def reconciled(
    left: Sequence[Record],
    right: Sequence[Record],
    key: Sequence[str],
    fields: Sequence[str] | None,
    *,
    tolerances: Mapping[str, Decimal],
) -> Reconciliation:
    lefts, left_repeated = indexed(left, key, "left")
    rights, right_repeated = indexed(right, key, "right")
    duplicated = left_repeated | right_repeated
    matched: list[Key] = []
    mismatched: list[Mismatch] = []
    for identity, record in lefts.items():
        if identity in duplicated or identity not in rights:
            continue
        other = rights[identity]
        compared = fields if fields is not None else sorted((set(record) | set(other)) - set(key))
        found = field_differences(identity, record, other, compared, tolerances=tolerances)
        if found:
            mismatched.extend(found)
        else:
            matched.append(identity)
    return Reconciliation(
        tuple(matched),
        tuple(mismatched),
        tuple(k for k in lefts if k not in rights and k not in duplicated),
        tuple(k for k in rights if k not in lefts and k not in duplicated),
        tuple(k for k in dict.fromkeys([*lefts, *rights]) if k in duplicated),
    )
