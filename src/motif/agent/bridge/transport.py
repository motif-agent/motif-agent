import base64
import json
import urllib.parse
import uuid
from typing import Any

from motif.agent.bridge.contract import HTTP_ACTION, Inspect, RequestRefused
from motif.agent.core.effects import MediatedContext
from motif.agent.core.kernel import Adapter, Operation, OperationKind, Route

MODULE = "bridge/transport.py"
DECODED_BODY_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})
INSTALL_HINT = "install a model SDK extra such as: pip install 'agent-base-code[anthropic]'"

try:
    import httpx2
except ImportError as error:
    raise ImportError(f"{MODULE}: httpx2: package is not installed; {INSTALL_HINT}") from error


def _body_of(request: httpx2.Request) -> Any:
    if not request.content:
        return None
    try:
        return json.loads(request.content)
    except ValueError as error:
        raise RequestRefused(f"{MODULE}: body: only JSON request bodies are mediated") from error


def _described(token: str, request: httpx2.Request) -> dict[str, Any]:
    return {
        "token": token,
        "method": request.method,
        "path": request.url.raw_path.split(b"?", 1)[0].decode("ascii"),
        "betas": sorted(
            part.strip()
            for value in request.headers.get_list("anthropic-beta")
            for part in value.split(",")
            if part.strip()
        ),
        "body": _body_of(request),
        "query": [
            [name, value]
            for name, value in urllib.parse.parse_qsl(
                request.url.query.decode("ascii"), keep_blank_values=True
            )
        ],
    }


class MediatedHttp:
    def __init__(
        self,
        resource: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        inspect: Inspect | None = None,
    ) -> None:
        if not resource:
            raise ValueError(f"{MODULE}: resource: must be non-empty")
        self.resource = resource
        self._upstream = transport or httpx2.AsyncHTTPTransport()
        self._inspect = inspect
        self._pending: dict[str, httpx2.Request] = {}

    @property
    def route(self) -> Route:
        return (OperationKind.MODEL_CALL, self.resource, HTTP_ACTION)

    @property
    def adapter(self) -> Adapter:
        return self._send

    def client(self, ctx: MediatedContext, **options: Any) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=_SeamTransport(self, ctx), **options)

    async def _mediate(self, ctx: MediatedContext, request: httpx2.Request) -> httpx2.Response:
        token = uuid.uuid4().hex
        described = _described(token, request)
        self._pending[token] = request
        try:
            reply = await ctx.invoke(*self.route, described)
        finally:
            self._pending.pop(token, None)
        return httpx2.Response(
            reply["status"],
            headers=[(name, value) for name, value in reply["headers"]],
            content=base64.b64decode(reply["body"]),
            request=request,
        )

    async def _send(self, content: bytes, operation: Operation) -> bytes:
        described = json.loads(content)
        request = self._pending.get(described["token"])
        if request is None:
            raise RequestRefused(f"{MODULE}: request: no pending request for this operation")
        if self._inspect is not None:
            self._inspect(described)
        response = await self._upstream.handle_async_request(request)
        try:
            body = await response.aread()
        finally:
            await response.aclose()
        reply = {
            "status": response.status_code,
            "headers": [
                [name, value]
                for name, value in response.headers.multi_items()
                if name.lower() not in DECODED_BODY_HEADERS
            ],
            "body": base64.b64encode(body).decode("ascii"),
        }
        return json.dumps(reply).encode("utf-8")


class _SeamTransport(httpx2.AsyncBaseTransport):
    def __init__(self, seam: MediatedHttp, ctx: MediatedContext) -> None:
        self._seam = seam
        self._ctx = ctx

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        return await self._seam._mediate(self._ctx, request)
