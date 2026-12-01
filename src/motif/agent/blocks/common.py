import re
from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from motif.agent.sdk import SdkError


class BlockInvalid(SdkError):
    """A standard block could not produce a valid result.

    Every block-specific error (``GenerationInvalid``, ``ExtractionInvalid``,
    ``ResponseInvalid`` for a provider reply, ...) derives from it, so
    ``except BlockInvalid`` handles any of them. The block made no external change: decide
    whether to retry with other input or attempts, ask the user, or fail the request.
    """


def comparable(name: str) -> str:
    return name.strip().casefold()


def part_of(value: Any, field: str | None) -> Any:
    for key in field.split(".") if field else ():
        value = value.get(key) if isinstance(value, dict) else None
    return value


def has_part(value: Any, field: str) -> bool:
    for key in field.split(".") if field else ():
        if not isinstance(value, dict) or key not in value:
            return False
        value = value[key]
    return True


def missing_fields(value: Any, fields: Iterable[str] | None) -> list[str]:
    return [field for field in fields or () if not has_part(value, field)]


def float_of(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return float(value)
    except OverflowError:
        return None


def is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def require_at_least(value: object, smallest: int, module: str, target: str) -> None:
    if not is_count(value) or value < smallest:  # type: ignore[operator]
        raise ValueError(f"{module}: {target}: must be at least {smallest}")


def is_empty(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def string_values(
    value: Any, path: str, *, keys_and_numbers: bool = True
) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, int | float) and not isinstance(value, bool):
        if keys_and_numbers:
            yield path, str(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            located = f"{path}.{key}" if path else key
            if keys_and_numbers:
                yield located, key
            yield from string_values(item, located, keys_and_numbers=keys_and_numbers)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from string_values(item, f"{path}[{index}]", keys_and_numbers=keys_and_numbers)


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
    value: Any, fields: Iterable[str] | None, origin: str, *, keys_and_numbers: bool = True
) -> list[tuple[str, str]]:
    if fields is None:
        return list(string_values(value, origin, keys_and_numbers=keys_and_numbers))
    return [
        located
        for field in fields
        for located in string_values(
            part_of(value, field),
            f"{origin}.{field}" if origin else field,
            keys_and_numbers=keys_and_numbers,
        )
    ]
