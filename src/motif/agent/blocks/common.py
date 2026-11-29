import re
from collections.abc import Iterable, Iterator, Sequence
from typing import Any


def comparable(name: str) -> str:
    return name.strip().casefold()


def part_of(value: Any, field: str | None) -> Any:
    for key in field.split(".") if field else ():
        value = value.get(key) if isinstance(value, dict) else None
    return value


def is_empty(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def string_values(value: Any, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from string_values(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from string_values(item, f"{path}[{index}]")


def object_response(response: Any, rejection: type[Exception], module: str) -> dict[str, Any]:
    if not isinstance(response, dict):
        raise rejection(f"{module}: response: must be a JSON object")
    return response


def is_name(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def compiled_pattern(expression: str, invalid_message: str) -> re.Pattern[str]:
    try:
        return re.compile(expression)
    except (re.error, TypeError) as invalid:
        raise ValueError(invalid_message) from invalid


type Rules = tuple[re.Pattern[str], ...]


def compiled_rules(module: str, target: str, rules: Sequence[str]) -> Rules:
    if isinstance(rules, str):
        raise ValueError(f"{module}: {target}: must be a sequence of patterns, not a string")
    return tuple(
        compiled_pattern(
            rule, f"{module}: {target}: rule {number} is not a valid regular expression"
        )
        for number, rule in enumerate(rules, start=1)
    )


def selected_strings(
    value: Any, fields: Iterable[str] | None, origin: str
) -> list[tuple[str, str]]:
    if fields is None:
        return list(string_values(value, origin))
    return [
        located
        for field in fields
        for located in string_values(
            part_of(value, field), f"{origin}.{field}" if origin else field
        )
    ]
