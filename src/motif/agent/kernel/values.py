import dataclasses
import functools
from collections.abc import Mapping
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Any

MODULE = "kernel/values.py"

MAX_CACHED_CLASSES = 256
MAX_FIXED_POINT_EXPONENT = 1000
JSON_SCALARS = (str, int, float, bool, type(None))


class Refused(TypeError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.located: list[str] = []


def refused(path: str, reason: str) -> TypeError:
    return TypeError(f"{MODULE}: {path}: {reason}")


def json_value(value: Any) -> Any:
    try:
        return converted(value)
    except Refused as refusal:
        path = "value" + "".join(reversed(refusal.located))
        raise refused(path, refusal.reason) from refusal.__cause__


def json_object(value: Any) -> dict[str, Any]:
    """``json_value`` for a value whose JSON form is an object, such as a frozen dataclass."""
    result = json_value(value)
    if not isinstance(result, dict):
        raise refused("value", f"{type(value).__name__} has no JSON object form")
    return result


@functools.lru_cache(maxsize=MAX_CACHED_CLASSES)
def init_fields(cls: Any) -> tuple[str, ...]:
    return tuple(field.name for field in dataclasses.fields(cls) if field.init)


def within(segment: str, refusal: Refused) -> Refused:
    refusal.located.append(segment)
    return refusal


def decimal_text(value: Decimal) -> str:
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and abs(exponent) <= MAX_FIXED_POINT_EXPONENT:
        return format(value, "f")
    return str(value)


def converted(value: Any) -> Any:  # noqa: C901, PLR0912 -- an ordered isinstance dispatch; the order decides the branch
    kind: Any = type(value)
    if kind is str or kind is int or kind is float or kind is bool or value is None:
        return value
    if kind is dict:
        return converted_mapping(value)
    if kind is list or kind is tuple:
        return converted_items(value)
    if isinstance(value, Enum):
        return converted(value.value)
    if isinstance(value, JSON_SCALARS):
        return value
    if isinstance(value, Decimal):
        return decimal_text(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return converted(to_dict())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        converted_fields: dict[str, Any] = {}
        for name in init_fields(kind):
            try:
                converted_fields[name] = converted(getattr(value, name))
            except Refused as refusal:
                raise within(f".{name}", refusal) from refusal.__cause__
        return converted_fields
    if isinstance(value, Mapping):
        return converted_mapping(value)
    if isinstance(value, list | tuple):
        return converted_items(value)
    if isinstance(value, set | frozenset):
        try:
            ordered = sorted(value)
        except TypeError as error:
            raise Refused("a set must hold mutually comparable items") from error
        return converted_items(ordered)
    raise Refused(f"{kind.__name__} has no JSON form")


def converted_mapping(value: Mapping[Any, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise Refused(f"keys must be strings, not {type(key).__name__}")
        try:
            result[key] = converted(item)
        except Refused as refusal:
            raise within(f".{key}", refusal) from refusal.__cause__
    return result


def converted_items(value: Any) -> list[Any]:
    result: list[Any] = []
    for index, item in enumerate(value):
        try:
            result.append(converted(item))
        except Refused as refusal:
            raise within(f"[{index}]", refusal) from refusal.__cause__
    return result


__all__ = ["json_object", "json_value"]
