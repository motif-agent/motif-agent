from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

MODULE = "blocks/reconcile/service.py"

type Record = Mapping[str, Any]
type Number = Decimal | int | float | str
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


def exact_number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str | Decimal):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def is_number(value: Any) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def agrees(left: Any, right: Any, tolerance: Decimal | None) -> bool:
    if tolerance is not None or (is_number(left) and is_number(right)):
        one, other = exact_number(left), exact_number(right)
        if one is not None and other is not None:
            return abs(one - other) <= (tolerance or Decimal(0))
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
        found = field_differences(identity, record, other, compared, tolerances)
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
