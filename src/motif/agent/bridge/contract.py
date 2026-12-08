import asyncio
import json
import re
from collections.abc import Callable, Mapping
from typing import Any

HTTP_ACTION = "http"

Inspect = Callable[[Mapping[str, Any]], None]


class RequestRefused(Exception): ...


class Owned:
    def __init__(self, resource: object, *, owned: bool) -> None:
        self._resource: object | None = resource if owned else None
        self._closing: asyncio.Future[None] | None = None

    async def aclose(self) -> None:
        if self._closing is None:
            resource, self._resource = self._resource, None
            self._closing = asyncio.ensure_future(_close(resource))
        await asyncio.shield(self._closing)


async def _close(resource: object | None) -> None:
    closing = getattr(resource, "aclose", None)
    if callable(closing):
        await closing()


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise ValueError(f"bridge/contract.py: duplicate key {key!r}")
        found[key] = value
    return found


def _no_constant(name: str) -> Any:
    raise ValueError(f"bridge/contract.py: {name} is not JSON")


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
                raise ValueError("bridge/contract.py: nested too deeply")
        elif token in "]}":
            depth -= 1


def strict_json(raw: bytes | str) -> Any:
    text = raw.decode("utf-8") if isinstance(raw, bytes | bytearray) else raw
    _check_depth(text)
    try:
        return json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_no_constant)
    except RecursionError as error:
        raise ValueError("bridge/contract.py: nested too deeply") from error
