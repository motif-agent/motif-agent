import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

MODULE = "core/digest.py"


class UnverifiableValue(TypeError): ...


def digest_of_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


MAX_OBJECT_STARTS = 32
MAX_JSON_DEPTH = 256
STRING_OR_BRACKET = re.compile(r'"(?:[^"\\]|\\.)*"?|[\[\]{}]')


@dataclass(frozen=True)
class Snapshot:
    content: bytes
    digest: str

    def __post_init__(self) -> None:
        if digest_of_bytes(self.content) != self.digest:
            raise UnverifiableValue(f"{MODULE}: snapshot: digest does not match content")

    @property
    def value(self) -> Any:
        return json.loads(self.content)


def _has_only_string_keys(value: Any) -> bool:
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _has_only_string_keys(item) for key, item in value.items()
        )
    if isinstance(value, list | tuple):
        return all(_has_only_string_keys(item) for item in value)
    return True


def _require_depth(value: Any) -> None:
    """Refuse a value nested deeper than strict_json reads back, before any recursive walk."""
    level: list[tuple[Any, int]] = [(value, 1)]
    while level:
        item, depth = level.pop()
        if isinstance(item, dict | list | tuple):
            if depth > MAX_JSON_DEPTH:
                raise UnverifiableValue(f"{MODULE}: value: nested deeper than {MAX_JSON_DEPTH}")
            children = item.values() if isinstance(item, dict) else item
            level.extend((child, depth + 1) for child in children)


def _require_string_keys(value: Any, path: str) -> None:
    if _has_only_string_keys(value):
        return
    _locate_non_string_key(value, path)


def _locate_non_string_key(value: Any, path: str) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise UnverifiableValue(
                    f"{MODULE}: {path}: dict keys must be str, got {type(key).__name__}"
                )
            _locate_non_string_key(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            _locate_non_string_key(item, f"{path}[{index}]")


def _exact_float(literal: str) -> float:
    number = float(literal)
    try:
        exact = Decimal(literal) == Decimal(repr(number))
    except InvalidOperation:
        exact = False
    if not exact:
        digits = sum(character.isdigit() for character in literal.split("e")[0].split("E")[0])
        raise UnverifiableValue(
            f"{MODULE}: exact_json: a number literal with {digits} digits cannot be "
            "held exactly as a float, so decoding it would silently change the value; send "
            "the amount as a string (for example a Decimal rendered with str) instead"
        )
    return number


class JsonRefused(ValueError): ...


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, item in pairs:
        if key in found:
            raise JsonRefused(
                f"{MODULE}: json: the key {key!r} appears twice, so the value depends on "
                "which copy a reader keeps; send each key once"
            )
        found[key] = item
    return found


def _no_constant(name: str) -> Any:
    raise JsonRefused(f"{MODULE}: json: {name} is not a JSON number; send it as a string")


def _finite_float(literal: str) -> float:
    number = float(literal)
    if math.isinf(number):
        raise JsonRefused(
            f"{MODULE}: json: the number literal overflows a float to Infinity; send it as a string"
        )
    return number


def _check_depth(text: str) -> None:
    if text.count("[") + text.count("{") <= MAX_JSON_DEPTH:
        return
    depth = 0
    for match in STRING_OR_BRACKET.finditer(text):
        token = match.group()
        if token in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise JsonRefused(f"{MODULE}: json: nested deeper than {MAX_JSON_DEPTH}")
        elif token in "]}":
            depth -= 1


def strict_json(content: bytes | str, *, parse_float: Callable[[str], Any] | None = None) -> Any:
    """JSON that only one reading fits: no repeated keys, NaN, Infinity or deep nesting."""
    text = content.decode("utf-8") if isinstance(content, bytes | bytearray) else content
    _check_depth(text)
    try:
        return json.loads(
            text,
            parse_float=_finite_float if parse_float is None else parse_float,
            parse_constant=_no_constant,
            object_pairs_hook=_unique_keys,
        )
    except RecursionError as error:
        raise JsonRefused(f"{MODULE}: json: nested too deeply") from error


def exact_json(content: bytes | str) -> Any:
    """``strict_json`` that also refuses inexact floats; every refusal is UnverifiableValue."""
    try:
        return strict_json(content, parse_float=_exact_float)
    except JsonRefused as refused:
        raise UnverifiableValue(str(refused)) from refused
    except ValueError as error:
        raise UnverifiableValue(f"{MODULE}: exact_json: not UTF-8 JSON: {error}") from error


def json_copy(value: Any) -> Any:
    """A deep copy made of JSON types; raises TypeError or ValueError for anything else."""
    _require_depth(value)
    _require_string_keys(value, "value")
    return json.loads(json.dumps(value, allow_nan=False))


def json_object_in(text: str) -> dict[str, Any] | None:
    """The first JSON object in the text, looking at no more than MAX_OBJECT_STARTS braces."""
    decoder = json.JSONDecoder()
    start = text.find("{")
    for _ in range(MAX_OBJECT_STARTS):
        if start < 0:
            return None
        try:
            found, _ = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            found = None
        if isinstance(found, dict):
            return found
        start = text.find("{", start + 1)
    return None


def canonical_json(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def canonical_bytes(value: object) -> bytes:
    return canonical_json(value).encode("utf-8")


def snapshot_of(value: Any) -> Snapshot:
    _require_depth(value)
    _require_string_keys(value, "value")
    try:
        content = canonical_bytes(value)
    except (TypeError, ValueError) as error:
        raise UnverifiableValue(f"{MODULE}: value: {error}") from error
    snapshot = object.__new__(Snapshot)
    object.__setattr__(snapshot, "content", content)
    object.__setattr__(snapshot, "digest", digest_of_bytes(content))
    return snapshot


__all__ = [
    "JsonRefused",
    "Snapshot",
    "UnverifiableValue",
    "canonical_bytes",
    "canonical_json",
    "digest_of_bytes",
    "json_copy",
    "json_object_in",
    "exact_json",
    "snapshot_of",
    "strict_json",
]
