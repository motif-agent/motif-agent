import json
import re
from collections.abc import Callable, Mapping
from typing import Any

HTTP_ACTION = "http"

Inspect = Callable[[Mapping[str, Any]], None]


class RequestRefused(Exception): ...


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise ValueError(f"duplicate key {key!r}")
        found[key] = value
    return found


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


MAXIMUM_DEPTH = 256
_STRING_OR_BRACKET = re.compile(r'"(?:[^"\\]|\\.)*"?|[\[\]{}]')


def _check_depth(text: str) -> None:
    if text.count("[") + text.count("{") <= MAXIMUM_DEPTH:
        return
    depth = 0
    for match in _STRING_OR_BRACKET.finditer(text):
        token = match.group()
        if token in "[{":
            depth += 1
            if depth > MAXIMUM_DEPTH:
                raise ValueError("nested too deeply")
        elif token in "]}":
            depth -= 1


def strict_json(raw: bytes | str) -> Any:
    """Parse JSON, refusing duplicate keys, NaN/Infinity and nesting deeper than MAXIMUM_DEPTH.

    The depth limit is checked here rather than left to the parser, whose limit depends on
    the interpreter version and the stack size.
    """
    text = raw.decode("utf-8") if isinstance(raw, bytes | bytearray) else raw
    _check_depth(text)
    try:
        return json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_no_constant)
    except RecursionError as error:
        raise ValueError("nested too deeply") from error
