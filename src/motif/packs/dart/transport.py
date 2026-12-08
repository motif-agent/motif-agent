"""The OpenDART provider: its origin and the transport that adds the API key.

An app registers the provider once, and the pack's blocks reach OpenDART only through it, so
every request is a mediated, audited ``model_call`` on ``dart.http``::

    app.provider(dart.PROVIDER, origins=[dart.ORIGIN], transport=dart.KeyTransport())

``KeyTransport`` takes the key as an argument or from the ``DART_API_KEY`` environment
variable, and adds it as the ``crtfc_key`` query parameter only on the way out, after
mediation: the audited request, the journal and any error message never hold it.
"""

import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import httpx2

MODULE = "packs/dart/transport.py"
PROVIDER = "dart"
ORIGIN = "https://opendart.fss.or.kr"
ENVIRONMENT = "DART_API_KEY"
KEY_PARAMETER = "crtfc_key"


class KeyTransport:
    """An upstream transport for ``app.provider`` that adds the OpenDART key to each request.

    ``upstream`` is the transport that sends the request; by default the one ``app.provider``
    would use, which honours the proxy environment. The app closes neither: call ``aclose``.
    """

    def __init__(self, key: str | None = None, *, upstream: Any = None) -> None:
        found = os.environ.get(ENVIRONMENT, "") if key is None else key
        if not isinstance(found, str) or not found.strip():
            raise ValueError(
                f"{MODULE}: key: give the OpenDART key as key= or in the {ENVIRONMENT} "
                "environment variable"
            )
        self._key = found.strip()
        self._upstream = upstream

    def __repr__(self) -> str:
        return "KeyTransport(key=<hidden>)"

    def _sender(self) -> Any:
        if self._upstream is None:
            from motif.agent.bridge.transport import EnvironmentTransport

            self._upstream = EnvironmentTransport()
        return self._upstream

    async def handle_async_request(self, request: "httpx2.Request") -> "httpx2.Response":
        import httpx2

        # A copy carries the key, so the request the caller and the audit see does not.
        keyed = httpx2.Request(
            request.method,
            request.url.copy_set_param(KEY_PARAMETER, self._key),
            headers=request.headers,
            content=request.content,
            extensions=request.extensions,
        )
        response: httpx2.Response = await self._sender().handle_async_request(keyed)
        return response

    async def aclose(self) -> None:
        if self._upstream is not None:
            await self._upstream.aclose()


__all__ = ["ENVIRONMENT", "KEY_PARAMETER", "ORIGIN", "PROVIDER", "KeyTransport"]
