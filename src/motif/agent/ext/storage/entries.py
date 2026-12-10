from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import datetime
from typing import Any, TypeAliasType, get_args, get_origin, get_type_hints

MODULE = "ext/storage/entries.py"

SUPPORTED_ENTRY_FIELD_TYPES: tuple[object, ...] = (str, str | None, datetime, int)


def _entry_field_type(hint: object) -> object:
    plain = hint.__value__ if isinstance(hint, TypeAliasType) else hint
    parts = get_args(plain)
    if get_origin(plain) is tuple and parts and all(part is str for part in parts):
        return plain
    return plain if plain in SUPPORTED_ENTRY_FIELD_TYPES else None


def checked_entry_fields(entry_type: type) -> dict[str, object]:
    if not is_dataclass(entry_type):
        raise TypeError(f"{MODULE}: {entry_type.__name__}: entry type is not a dataclass")
    hints = get_type_hints(entry_type)
    checked: dict[str, object] = {}
    for name in (field.name for field in fields(entry_type)):
        field_type = _entry_field_type(hints[name])
        if field_type is None:
            raise TypeError(
                f"{MODULE}: {entry_type.__name__}.{name}: "
                "entry field must be str, str | None, datetime, int or a tuple of str"
            )
        checked[name] = field_type
    return checked


def encode_entry(entry: Any) -> dict[str, object]:
    encoded: dict[str, object] = {}
    for field in fields(entry):
        value = getattr(entry, field.name)
        if isinstance(value, datetime):
            encoded[field.name] = value.isoformat()
        else:
            encoded[field.name] = list(value) if isinstance(value, tuple) else value
    return encoded


def _decoded_field(name: str, field_type: object, value: object) -> object:
    if field_type is int:
        if type(value) is not int:
            raise ValueError(f"{MODULE}: entry field '{name}' is not an integer")
        return value
    if get_origin(field_type) is tuple:
        if (
            not isinstance(value, list)
            or len(value) != len(get_args(field_type))
            or not all(isinstance(part, str) for part in value)
        ):
            raise ValueError(
                f"{MODULE}: entry field '{name}' is not a list of "
                f"{len(get_args(field_type))} strings"
            )
        return tuple(value)
    if value is None and field_type == (str | None):
        return None
    if not isinstance(value, str):
        raise ValueError(f"{MODULE}: entry field '{name}' is not a string")
    return datetime.fromisoformat(value) if field_type is datetime else value


def decode_entry[E](entry_type: type[E], field_types: Mapping[str, object], raw: object) -> E:
    if not isinstance(raw, dict) or set(raw) != set(field_types):
        raise ValueError(f"{MODULE}: entry has unexpected fields")
    values = {
        name: _decoded_field(name, field_type, raw[name])
        for name, field_type in field_types.items()
    }
    return entry_type(**values)


__all__ = ["checked_entry_fields", "decode_entry", "encode_entry"]
