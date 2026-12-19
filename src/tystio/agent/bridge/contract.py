import asyncio
import base64
import json
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

HTTP_ACTION = "http"
HEADER_ENCODING = "latin-1"
TOKEN_FIELD = "token"
_HELD_TOKEN: ContextVar[str | None] = ContextVar("tystio_bridge_held_token", default=None)

Inspect = Callable[[Mapping[str, Any]], None]


MODULE = "bridge/contract.py"


class RequestRefused(Exception): ...


class ResponseTooLarge(RuntimeError):
    def __init__(self, limit: int) -> None:
        """An upstream reply body over ``limit`` bytes, refused by every seam alike."""
        super().__init__(f"{MODULE}: response: larger than {limit} bytes")
        self.limit = limit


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


def encoded_reply(status: int, headers: Iterable[tuple[str, str]], body: bytes) -> bytes:
    """The upstream reply as the operation result: status, header pairs and base64 body."""
    reply = {
        "status": status,
        "headers": [[name, value] for name, value in headers],
        "body": base64.b64encode(body).decode("ascii"),
    }
    return json.dumps(reply).encode("utf-8")


def reply_body(reply: Mapping[str, Any]) -> bytes:
    return base64.b64decode(reply["body"], validate=True)


def header_text(raw: Iterable[tuple[bytes, bytes]]) -> list[tuple[str, str]]:
    """Lower-case names and values as latin-1 text, so that header_bytes gives the bytes back."""
    return [
        (name.decode(HEADER_ENCODING).lower(), value.decode(HEADER_ENCODING)) for name, value in raw
    ]


def _value_bytes(value: str) -> bytes:
    try:
        return value.encode(HEADER_ENCODING)
    except UnicodeEncodeError:
        return value.encode("utf-8")


def header_bytes(pairs: Iterable[Iterable[str]]) -> list[tuple[bytes, bytes]]:
    """A value outside latin-1, as an older record may hold, is sent as UTF-8."""
    return [(_value_bytes(name), _value_bytes(value)) for name, value in pairs]


def without_token(described: Mapping[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in described.items() if name != TOKEN_FIELD}


@contextmanager
def holding(token: str) -> Iterator[None]:
    """The held request's token reaches the adapter here, never in the mediated content."""
    marker = _HELD_TOKEN.set(token)
    try:
        yield
    finally:
        _HELD_TOKEN.reset(marker)


def held_token(described: Any) -> str | None:
    """The token of the request being mediated, else the one a direct adapter call names."""
    held = _HELD_TOKEN.get()
    if held is not None:
        return held
    named = described.get(TOKEN_FIELD) if isinstance(described, Mapping) else None
    return named if isinstance(named, str) else None


__all__ = ["HTTP_ACTION", "Inspect", "RequestRefused", "ResponseTooLarge"]
