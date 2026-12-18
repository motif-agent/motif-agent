import dataclasses
import inspect
import types
import typing
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from types import MappingProxyType
from typing import Annotated, Any, Literal, TypeGuard, Union

MODULE = "sdk/schema.py"

NAMED_PARAMETERS = frozenset(
    {inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY}
)

type Convert = Callable[[Any, str], Any]

DECIMAL_SCHEMA = MappingProxyType({"type": ["string", "number"]})
TEXT_SCHEMA = MappingProxyType({"type": "string"})


def unsupported(annotation: Any) -> TypeError:
    return TypeError(
        f"{MODULE}: type: {annotation!r} is not supported; use str, int, float, bool, Decimal, "
        "date, Enum, Literal, Optional, list, dict[str, ...] or a dataclass, or pass a parse "
        "function with a response_schema"
    )


def rejected(path: str, reason: str) -> ValueError:
    return ValueError(f"{MODULE}: {path}: {reason}")


def is_dataclass_type(value: Any) -> TypeGuard[type[Any]]:
    return isinstance(value, type) and dataclasses.is_dataclass(value)


def schema_of(annotation: Any) -> dict[str, Any]:
    return compiled(annotation, frozenset())[0]


def parameters_schema(function: Callable[..., Any]) -> dict[str, Any]:
    """JSON Schema of a function's arguments; a default makes one optional."""
    hints = typing.get_type_hints(function, include_extras=True)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, parameter in inspect.signature(function).parameters.items():
        if parameter.kind not in NAMED_PARAMETERS:
            raise TypeError(f"{MODULE}: {function.__name__}: parameter '{name}' has no JSON shape")
        if name not in hints:
            raise TypeError(f"{MODULE}: {function.__name__}: parameter '{name}' has no annotation")
        properties[name] = _textual_decimals(schema_of(hints[name]))
        if parameter.default is inspect.Parameter.empty:
            required.append(name)
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _textual_decimals(schema: Any) -> Any:
    """Tool arguments reach the function unconverted, so a Decimal is asked for as text."""
    if isinstance(schema, dict) and schema.get("type") == DECIMAL_SCHEMA["type"]:
        return {**schema, **TEXT_SCHEMA}
    if isinstance(schema, dict):
        return {key: _textual_decimals(value) for key, value in schema.items()}
    if isinstance(schema, list):
        return [_textual_decimals(item) for item in schema]
    return schema


def parser_of[T](cls: type[T]) -> Callable[[Mapping[str, Any]], T]:
    convert = compiled(cls, frozenset())[1]

    def parse(value: Mapping[str, Any]) -> T:
        return typing.cast(T, convert(value, "response"))

    return parse


def compiled(annotation: Any, active: frozenset[Any]) -> tuple[dict[str, Any], Convert]:  # noqa: C901, PLR0912 -- an ordered type dispatch; the order decides the schema
    origin = typing.get_origin(annotation)
    arguments = typing.get_args(annotation)
    if origin is Annotated:
        return described(arguments, active)
    if annotation is bool:
        return {"type": "boolean"}, typed_scalar(bool, "a boolean")
    if annotation is int:
        return {"type": "integer"}, integer
    if annotation is float:
        return {"type": "number"}, number
    if annotation is str:
        return {"type": "string"}, typed_scalar(str, "a string")
    if annotation is Any:
        return {}, anything
    if annotation is Decimal:
        return dict(DECIMAL_SCHEMA), decimal
    if annotation is date:
        return {"type": "string", "format": "date"}, calendar_date
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return enumerated([member.value for member in annotation], annotation)
    if origin is Literal:
        return enumerated(list(arguments), None)
    if origin in (Union, types.UnionType):
        return union(arguments, active)
    if annotation in (list, Sequence):
        return array(Any, list, active)
    if annotation in (dict, Mapping):
        return mapping(Any, active)
    if origin in (list, tuple, Sequence) and arguments:
        if origin is tuple and (len(arguments) != 2 or arguments[1] is not Ellipsis):
            raise unsupported(annotation)
        return array(arguments[0], tuple if origin is tuple else list, active)
    if origin in (dict, Mapping) and len(arguments) == 2 and arguments[0] is str:
        return mapping(arguments[1], active)
    if is_dataclass_type(annotation):
        return record(annotation, active)
    raise unsupported(annotation)


def described(arguments: tuple[Any, ...], active: frozenset[Any]) -> tuple[dict[str, Any], Convert]:
    schema, convert = compiled(arguments[0], active)
    notes = [note for note in arguments[1:] if isinstance(note, str)]
    return ({**schema, "description": " ".join(notes)} if notes else schema), convert


def typed_scalar(kind: type, described: str) -> Convert:
    def convert(value: Any, path: str) -> Any:
        if not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
            raise rejected(path, f"must be {described}")
        return value

    return convert


def integer(value: Any, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise rejected(path, "must be an integer")
    return value


def number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise rejected(path, "must be a number")
    try:
        return float(value)
    except OverflowError as error:
        raise rejected(path, "must be a number a float can hold") from error


def decimal(value: Any, path: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise rejected(path, "must be a decimal number")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation as error:
        raise rejected(path, "must be a decimal number") from error
    if not parsed.is_finite():
        raise rejected(path, "must be a finite decimal number")
    return parsed


def calendar_date(value: Any, path: str) -> date:
    if not isinstance(value, str):
        raise rejected(path, "must be a date written as YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise rejected(path, "must be a date written as YYYY-MM-DD") from error


def enumerated(values: list[Any], enum: type[Enum] | None) -> tuple[dict[str, Any], Convert]:
    def convert(value: Any, path: str) -> Any:
        if not any(type(value) is type(allowed) and value == allowed for allowed in values):
            raise rejected(path, f"must be one of {', '.join(map(repr, values))}")
        return value if enum is None else enum(value)

    return {"enum": values}, convert


def anything(value: Any, path: str) -> Any:
    return value


def union(arguments: tuple[Any, ...], active: frozenset[Any]) -> tuple[dict[str, Any], Convert]:
    present = [argument for argument in arguments if argument is not type(None)]
    optional = len(present) < len(arguments)
    parts = [compiled(argument, active) for argument in present]
    schemas = [schema for schema, _ in parts] + ([{"type": "null"}] if optional else [])

    def convert(value: Any, path: str) -> Any:
        if value is None and optional:
            return None
        for _, inner in parts:
            try:
                return inner(value, path)
            except ValueError:
                continue
        raise rejected(path, "matches none of the allowed types")

    return {"anyOf": schemas}, convert


def array(item: Any, kind: type, active: frozenset[Any]) -> tuple[dict[str, Any], Convert]:
    schema, inner = compiled(item, active)

    def convert(value: Any, path: str) -> Any:
        if not isinstance(value, list):
            raise rejected(path, "must be a list")
        return kind(inner(element, f"{path}[{index}]") for index, element in enumerate(value))

    return {"type": "array", "items": schema}, convert


def mapping(item: Any, active: frozenset[Any]) -> tuple[dict[str, Any], Convert]:
    schema, inner = compiled(item, active)

    def convert(value: Any, path: str) -> Any:
        if not isinstance(value, dict):
            raise rejected(path, "must be an object")
        return {key: inner(element, f"{path}.{key}") for key, element in value.items()}

    return {"type": "object", "additionalProperties": schema}, convert


def record(cls: type, active: frozenset[Any]) -> tuple[dict[str, Any], Convert]:
    if cls in active:
        raise TypeError(f"{MODULE}: type: {cls.__name__} refers to itself, which is not supported")
    hints = typing.get_type_hints(cls, include_extras=True)
    fields = [field for field in dataclasses.fields(cls) if field.init]
    parts = {field.name: compiled(hints[field.name], active | {cls}) for field in fields}
    required = [
        field.name
        for field in fields
        if field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
    ]
    schema = {
        "type": "object",
        "properties": {name: part[0] for name, part in parts.items()},
        "required": required,
        "additionalProperties": False,
    }

    def convert(value: Any, path: str) -> Any:
        if not isinstance(value, dict):
            raise rejected(path, "must be an object")
        missing = [name for name in required if name not in value]
        if missing:
            raise rejected(path, f"is missing {', '.join(missing)}")
        unknown = sorted(set(value) - set(parts))
        if unknown:
            raise rejected(path, f"has unknown fields {', '.join(unknown)}")
        return cls(
            **{name: parts[name][1](element, f"{path}.{name}") for name, element in value.items()}
        )

    return schema, convert


__all__ = [
    "is_dataclass_type",
    "parameters_schema",
    "parser_of",
    "schema_of",
]
