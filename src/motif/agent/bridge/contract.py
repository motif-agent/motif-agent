import asyncio
import base64
import json
from collections.abc import Callable, Iterable, Mapping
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
