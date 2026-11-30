import dataclasses
from collections.abc import Mapping
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Any

JSON_SCALARS = (str, int, float, bool, type(None))


def refused(path: str, reason: str) -> TypeError:
    return TypeError(f"blocks/values.py: {path}: {reason}")


def json_value(value: Any) -> Any:
    return converted(value, "value")


def converted(value: Any, path: str) -> Any:
    if isinstance(value, Enum):
        return converted(value.value, path)
    if isinstance(value, JSON_SCALARS):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return converted(to_dict(), path)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: converted(getattr(value, field.name), f"{path}.{field.name}")
            for field in dataclasses.fields(value)
            if field.init
        }
    if isinstance(value, Mapping):
        return {key_of(key, path): converted(item, f"{path}.{key}") for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [converted(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if isinstance(value, set | frozenset):
        try:
            ordered = sorted(value)
        except TypeError as error:
            raise refused(path, "a set must hold mutually comparable items") from error
        return [converted(item, f"{path}[{index}]") for index, item in enumerate(ordered)]
    raise refused(path, f"{type(value).__name__} has no JSON form")


def key_of(key: Any, path: str) -> str:
    if not isinstance(key, str):
        raise refused(path, f"keys must be strings, not {type(key).__name__}")
    return key
