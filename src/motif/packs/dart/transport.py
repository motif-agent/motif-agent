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
    """Adds the key (argument or ``DART_API_KEY``) after mediation; the caller closes it."""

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
