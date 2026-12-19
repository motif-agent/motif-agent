import secrets
import urllib.parse
from collections.abc import AsyncIterable, Callable, Iterable
from types import MappingProxyType
from typing import Any

from tystio.agent.bridge.contract import (
    TOKEN_FIELD,
    RequestRefused,
    ResponseTooLarge,
    held_token,
    holding,
    without_token,
)
from tystio.agent.kernel.digest import strict_json
from tystio.agent.kernel.effects.outcome import MediatedContext
from tystio.agent.kernel.operation import Route

REQUEST_TOKEN_BYTES = 16
DEFAULT_MEDIATED_BYTES = 32 * 1024 * 1024
DEFAULT_PORTS = MappingProxyType({"http": 80, "https": 443})

Describe = Callable[[str], dict[str, Any]]


def url_origin(url: str) -> str | None:
    """Every seam's origin: lower-case ``scheme://host:port``, IPv6 in brackets; else ``None``."""
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = parts.hostname
    if scheme not in DEFAULT_PORTS or not host:
        return None
    shown = f"[{host}]" if ":" in host else host
    return f"{scheme}://{shown}:{DEFAULT_PORTS[scheme] if port is None else port}"


def checked_origin(module: str, name: str, value: object) -> str:
    """The origin of an http(s) ``scheme://host[:port]``; errors never repeat ``value``."""
    found = url_origin(value) if isinstance(value, str) else None
    if found is None or not isinstance(value, str):
        raise ValueError(f"{module}: {name}: must be an absolute http(s) URL")
    parts = urllib.parse.urlsplit(value)
    extra = parts.username or parts.password or parts.query or parts.fragment
    if extra or "?" in value or "#" in value or parts.path not in {"", "/"}:
        raise ValueError(
            f"{module}: {name}: must be scheme://host[:port], with no user name, password, path, "
            "query or fragment"
        )
    return found


def checked_origins(
    module: str, origins: Iterable[str], bare: Callable[[str], str]
) -> frozenset[str]:
    """Each origin through ``bare``; one string in place of a collection, or none, is refused."""
    if isinstance(origins, str):
        raise ValueError(f"{module}: origins: pass a collection of origins, not one string")
    checked = frozenset(bare(origin) for origin in origins)
    if not checked:
        raise ValueError(f"{module}: origins: name at least one upstream origin")
    return checked


def origin_refused(module: str, shown: str) -> RequestRefused:
    return RequestRefused(f"{module}: origin: {shown} is not an allowed upstream")


def require_limit(module: str, max_bytes: int) -> int:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
        raise ValueError(f"{module}: max_bytes: must be a positive whole number of bytes")
    return max_bytes


def json_body(module: str, content: bytes | None) -> Any:
    """``None`` for no body; a body that is not JSON with unique keys is refused."""
    if not content:
        return None
    try:
        return strict_json(content)
    except ValueError as error:
        raise RequestRefused(
            f"{module}: body: only JSON request bodies with unique keys are mediated"
        ) from error


def described_request(
    token: str,
    *,
    method: str,
    path: str,
    query: str,
    betas: list[str],
    body: Any,
    **details: Any,
) -> dict[str, Any]:
    """What mediation sees of a request: method, path, betas, body, query pairs and ``details``."""
    return {
        "token": token,
        "method": method,
        "path": path,
        "betas": betas,
        "body": body,
        "query": [
            [name, value] for name, value in urllib.parse.parse_qsl(query, keep_blank_values=True)
        ],
        **details,
    }


class BoundedBody:
    def __init__(self, limit: int, declared: str) -> None:
        """A declared length or a body over ``limit`` raises ``ResponseTooLarge``."""
        self._limit = limit
        self._body = bytearray()
        length = declared.strip().lstrip("0")
        if length.isascii() and length.isdigit():
            if len(length) > len(str(limit)) or int(length) > limit:
                raise ResponseTooLarge(limit)

    def _add(self, chunk: bytes) -> None:
        self._body += chunk
        if len(self._body) > self._limit:
            raise ResponseTooLarge(self._limit)

    def read(self, chunks: Iterable[bytes]) -> bytes:
        for chunk in chunks:
            self._add(chunk)
        return bytes(self._body)

    async def aread(self, chunks: AsyncIterable[bytes]) -> bytes:
        async for chunk in chunks:
            self._add(chunk)
        return bytes(self._body)


class PendingRequests[T]:
    def __init__(self, module: str) -> None:
        """Requests held while mediation decides; the adapter finds one only by its held token."""
        self._module = module
        self._held: dict[str, T] = {}

    async def invoke(
        self, ctx: MediatedContext, route: Route, request: T, *, describe: Describe
    ) -> Any:
        token = secrets.token_hex(REQUEST_TOKEN_BYTES)
        described = describe(token)
        self._held[token] = request
        try:
            with holding(token):
                return await ctx.invoke(*route, without_token(described))
        finally:
            self._held.pop(token, None)

    def claim(self, content: bytes) -> tuple[T, dict[str, Any]]:
        """The held request and what ``inspect`` sees: the mediated content with its token."""
        described = strict_json(content)
        token = held_token(described)
        request = None if token is None else self._held.get(token)
        if request is None:
            raise RequestRefused(f"{self._module}: request: no pending request for this operation")
        return request, {**described, TOKEN_FIELD: token}


__all__ = ["DEFAULT_MEDIATED_BYTES"]
