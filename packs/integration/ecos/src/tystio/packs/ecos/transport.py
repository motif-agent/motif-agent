"""``KeyTransport`` puts the ECOS key into the request path and refuses oversized responses."""

import os
import re
from typing import TYPE_CHECKING, Any, cast

from tystio.packs.ecos.response import ResponseError

if TYPE_CHECKING:
    import httpx2

MODULE = "packs/ecos/transport.py"
PROVIDER = "ecos"
ORIGIN = "https://ecos.bok.or.kr"
ENVIRONMENT = "ECOS_API_KEY"
KEY_PARAMETER = "key"
KEY_SEGMENT = 3
KEY = re.compile(r"[A-Za-z0-9]{1,64}")
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


def _key(key: str | None) -> str:
    found = os.environ.get(ENVIRONMENT, "") if key is None else key
    if not isinstance(found, str) or not KEY.fullmatch(found.strip()):
        raise ValueError(
            f"{MODULE}: key: give the key as key= or in the {ENVIRONMENT} environment variable; "
            "an ECOS key is letters and digits"
        )
    return found.strip()


class _PathKey:
    def __init__(self, upstream: Any) -> None:
        self._upstream = upstream

    async def handle_async_request(self, request: "httpx2.Request") -> "httpx2.Response":
        import httpx2

        # Why: ECOS takes the key as the path segment after the service name; it arrives
        # here as a query parameter so CredentialTransport still hides it in every error.
        key = request.url.params[KEY_PARAMETER]
        parts = request.url.path.split("/")
        parts.insert(KEY_SEGMENT, key)
        url = request.url.copy_remove_param(KEY_PARAMETER).copy_with(path="/".join(parts))
        keyed = httpx2.Request(
            request.method,
            url,
            headers=request.headers,
            content=request.content,
            extensions=request.extensions,
        )
        reply: httpx2.Response = await self._upstream.handle_async_request(keyed)
        return reply


class KeyTransport:
    """Key from the argument or ``ECOS_API_KEY``; bodies over 10 MiB are refused; caller closes."""

    def __init__(  # noqa: TYS101 -- the key is what the transport holds
        self, key: str | None = None, *, upstream: Any = None
    ) -> None:
        from tystio.agent.bridge.transport import CredentialTransport, EnvironmentTransport

        checked = _key(key)
        self._upstream = EnvironmentTransport() if upstream is None else upstream
        self._owned = upstream is None
        self._keyed = CredentialTransport(
            key=checked,
            query=KEY_PARAMETER,
            max_bytes=MAX_RESPONSE_BYTES,
            upstream=cast("httpx2.AsyncBaseTransport", _PathKey(self._upstream)),
        )

    def __repr__(self) -> str:
        return "KeyTransport(key=<hidden>)"

    async def handle_async_request(self, request: "httpx2.Request") -> "httpx2.Response":
        """Oversized bodies raise ``ResponseError``; upstream errors never carry the key."""
        from tystio.agent.bridge.transport import ResponseTooLarge, UpstreamError

        failure: Exception | None = None
        try:
            return await self._keyed.handle_async_request(request)
        except ResponseTooLarge as error:
            failure = ResponseError("too large", f"larger than {error.limit} bytes")
        except UpstreamError as error:
            failure = RuntimeError(f"{MODULE}: upstream: {error.kind}: {error.detail}")
        # Why: raised outside the except block so __context__ stays None; `from None` would
        # still keep the upstream error, which may hold the keyed request, as __context__.
        raise failure

    async def aclose(self) -> None:
        """Closes the upstream made here, once; an injected upstream is borrowed and left open."""
        owned, self._owned = self._owned, False
        if owned:
            await self._upstream.aclose()


__all__ = ["ENVIRONMENT", "ORIGIN", "PROVIDER", "KeyTransport"]
