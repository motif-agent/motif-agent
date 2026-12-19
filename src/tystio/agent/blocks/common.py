import re
from collections.abc import Iterable, Iterator, Mapping, Sequence, Sized
from decimal import (
    MAX_PREC,
    Context,
    Decimal,
    DecimalException,
    Inexact,
    InvalidOperation,
    Overflow,
)
from typing import Any

from tystio.agent.kernel.checks import is_nonempty_text
from tystio.agent.kernel.digest import canonical_json
from tystio.agent.sdk import Diagnostic, SdkError, Verdict, VerificationResult

MAX_TEXT_CHARS = 1_000_000
MAX_ITEMS = 10_000
EVIDENCE_CONFLICT = "evidence_conflict"
EVIDENCE_MISSING = "evidence_missing"
FIELD_MISSING = "field_missing"


class BlockInvalid(SdkError): ...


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


def fields_missing(fields: Iterable[str]) -> VerificationResult:
    """A candidate without a field the verifier reads fails; it is the candidate that is wrong."""
    return VerificationResult(
        Verdict.FAIL, tuple(Diagnostic(FIELD_MISSING, field) for field in fields)
    )


def float_of(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return float(value)
    except OverflowError:
        return None


def lossless() -> Context:
    return Context(prec=MAX_PREC, traps=[InvalidOperation, Overflow, Inexact])


def exact_number(value: Any) -> Decimal | None:
    """The value with every digit kept; None when it is not a finite number."""
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        return None
    try:
        number = lossless().create_decimal(value)
    except DecimalException:
        return None
    return number if number.is_finite() else None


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


def require_bounded_text(module: str, target: str, text: object) -> None:
    """Refuse anything but a string of at most ``MAX_TEXT_CHARS`` characters."""
    if not isinstance(text, str):
        raise ValueError(f"{module}: {target}: must be a string")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"{module}: {target}: must not exceed {MAX_TEXT_CHARS} characters")


def require_bounded_count(module: str, target: str, items: Sized) -> None:
    if len(items) > MAX_ITEMS:
        raise ValueError(f"{module}: {target}: must not hold more than {MAX_ITEMS} items")


def require_bounded_json(module: str, target: str, value: object) -> None:
    """Refuse a JSON form over ``MAX_TEXT_CHARS`` characters; the runtime refuses non-JSON."""
    try:
        written = canonical_json(value)
    except (TypeError, ValueError):
        return
    if len(written) > MAX_TEXT_CHARS:
        raise ValueError(
            f"{module}: {target}: its JSON form must not exceed {MAX_TEXT_CHARS} characters"
        )


def compiled_pattern(expression: str, invalid_message: str) -> re.Pattern[str]:
    try:
        return re.compile(expression)
    except (re.error, TypeError) as invalid:
        raise ValueError(invalid_message) from invalid


type Rules = tuple[re.Pattern[str], ...]
type PatternTable = Mapping[str, Sequence[str]]


def string_tuple(module: str, target: str, values: Iterable[str]) -> tuple[str, ...]:
    if isinstance(values, str):
        raise ValueError(f"{module}: {target}: must be a sequence of strings, not one string")
    return tuple(values)


def compiled_rules(module: str, target: str, rules: Sequence[str]) -> Rules:
    return tuple(
        compiled_pattern(
            rule, f"{module}: {target}: rule {number} is not a valid regular expression"
        )
        for number, rule in enumerate(string_tuple(module, target, rules), start=1)
    )


def require_pattern_table(module: str, target: str, table: PatternTable, *, entry: str) -> None:
    if not isinstance(table, Mapping):
        raise ValueError(f"{module}: {target}: must map each {entry} to its patterns")
    for name, patterns in table.items():
        if not is_nonempty_text(name):
            raise ValueError(f"{module}: {target}: each {entry} must be a non-empty string")
        compiled_rules(module, f"{target}.{name}", patterns)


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
