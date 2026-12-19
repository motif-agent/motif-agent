from typing import Any

from tystio.agent.bridge.contract import Owned
from tystio.agent.bridge.transport import MediatedHttp
from tystio.agent.kernel.effects.outcome import MediatedContext

MODULE = "bridge/transport_httpx.py"
DEFAULT_TIMEOUT_SECONDS = 600.0
TIMEOUT_PARTS = ("connect", "read", "write", "pool")
INSTALL_HINT = (
    "install the SDK extra that uses httpx, for example: pip install 'tystio-agent[ollama]'"
)

try:
    import httpx
    import httpx2
except ImportError as error:
    raise ImportError(
        f"{MODULE}: {error.name}: package is not installed; {INSTALL_HINT}"
    ) from error


def _extensions_of(request: httpx.Request) -> dict[str, Any]:
    default_timeout = dict.fromkeys(TIMEOUT_PARTS, DEFAULT_TIMEOUT_SECONDS)
    return {"timeout": default_timeout, **request.extensions}


class _ClientBridge(httpx.AsyncBaseTransport):
    def __init__(self, client: httpx2.AsyncClient, *, owned: bool) -> None:
        self._client = client
        self._ownership = Owned(client, owned=owned)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        mediated = await self._client.send(
            httpx2.Request(
                request.method,
                str(request.url),
                headers=request.headers.raw,
                content=request.content,
                extensions=_extensions_of(request),
            )
        )
        return httpx.Response(
            mediated.status_code,
            headers=mediated.headers.raw,
            content=mediated.content,
            request=request,
        )

    async def aclose(self) -> None:
        await self._ownership.aclose()


class HttpxBridge(_ClientBridge):
    def __init__(self, http: MediatedHttp, ctx: MediatedContext, **options: Any) -> None:
        super().__init__(http.client(ctx, **options), owned=True)


def httpx_transport(client: httpx2.AsyncClient) -> httpx.AsyncBaseTransport:
    """An httpx transport over a mediated ``client``; closing the transport leaves it open."""
    return _ClientBridge(client, owned=False)


__all__ = ["HttpxBridge", "httpx_transport"]
