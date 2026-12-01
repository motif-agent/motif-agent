from typing import Any

from motif.agent.bridge.contract import Owned
from motif.agent.bridge.transport import MediatedHttp
from motif.agent.core.effects import MediatedContext

MODULE = "bridge/transport_httpx.py"
DEFAULT_TIMEOUT_SECONDS = 600.0
TIMEOUT_PARTS = ("connect", "read", "write", "pool")
INSTALL_HINT = (
    "install the SDK extra that uses httpx, for example: pip install 'motif-agent[ollama]'"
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


class HttpxBridge(httpx.AsyncBaseTransport):
    def __init__(self, http: MediatedHttp, ctx: MediatedContext, **options: Any) -> None:
        self._client = http.client(ctx, **options)
        self._ownership = Owned(self._client, owned=True)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        mediated = await self._client.send(
            httpx2.Request(
                request.method,
                str(request.url),
                headers=request.headers.multi_items(),
                content=request.content,
                extensions=_extensions_of(request),
            )
        )
        return httpx.Response(
            mediated.status_code,
            headers=mediated.headers.multi_items(),
            content=mediated.content,
            request=request,
        )

    async def aclose(self) -> None:
        await self._ownership.aclose()


def httpx_transport(http: MediatedHttp, ctx: MediatedContext, **options: Any) -> HttpxBridge:
    return HttpxBridge(http, ctx, **options)
