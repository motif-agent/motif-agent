import asyncio
import base64
import json
import urllib.parse
import uuid
from collections.abc import Callable, Iterator
from typing import Any, cast

from motif.agent.bridge.contract import HTTP_ACTION, Inspect, RequestRefused, strict_json
from motif.agent.core.effects import MediatedContext
from motif.agent.core.mediation.kernel import Adapter, Operation, OperationKind, Route

MODULE = "bridge/bedrock_boto.py"

try:
    from botocore.awsrequest import AWSResponse  # type: ignore[import-untyped]
    from botocore.httpsession import URLLib3Session  # type: ignore[import-untyped]
except ImportError as error:
    raise ImportError(
        f"{MODULE}: botocore: package is not installed; "
        "install it with: pip install 'motif-agent[bedrock]'"
    ) from error

BEDROCK_HEADER_PREFIX = "x-amzn-bedrock-"
BEFORE_SEND_EVENT = "before-send.bedrock-runtime"

Send = Callable[[Any], Any]


def _described(token: str, request: Any) -> dict[str, Any]:
    parts = urllib.parse.urlsplit(request.url)
    body = request.body
    if isinstance(body, str):
        body = body.encode("utf-8")
    if body is not None and not isinstance(body, bytes):
        raise RequestRefused(f"{MODULE}: body: only in-memory request bodies are mediated")
    try:
        parsed = strict_json(body) if body else None
    except ValueError as error:
        raise RequestRefused(
            f"{MODULE}: body: only JSON request bodies with unique keys are mediated"
        ) from error
    return {
        "token": token,
        "method": request.method,
        "host": parts.hostname or "",
        "path": parts.path,
        "betas": [],
        "headers": sorted(
            name.lower()
            for name in request.headers
            if name.lower().startswith(BEDROCK_HEADER_PREFIX)
        ),
        "body": parsed,
        "query": [
            [name, value]
            for name, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        ],
    }


def _session_send_of(client: Any) -> Send:
    session = getattr(getattr(client, "_endpoint", None), "http_session", None)
    send = getattr(session, "send", None)
    if callable(send):
        return cast(Send, send)
    return cast(Send, URLLib3Session().send)


class _ReplayedBody:
    def __init__(self, content: bytes) -> None:
        self._content = content

    def stream(self, amt: int = 1024) -> Iterator[bytes]:
        if self._content:
            yield self._content

    def read(self, amt: int | None = None) -> bytes:
        content, self._content = self._content, b""
        return content

    def close(self) -> None:
        self._content = b""


class MediatedBoto:
    def __init__(
        self,
        resource: str,
        *,
        send: Send | None = None,
        inspect: Inspect | None = None,
    ) -> None:
        if not resource:
            raise ValueError(f"{MODULE}: resource: must be non-empty")
        self.resource = resource
        self._upstream = send
        self._inspect = inspect
        self._pending: dict[str, tuple[Any, Send]] = {}

    @property
    def route(self) -> Route:
        return (OperationKind.MODEL_CALL, self.resource, HTTP_ACTION)

    @property
    def adapter(self) -> Adapter:
        return self._send

    def install(
        self,
        client: Any,
        ctx: MediatedContext,
        *,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> Any:
        try:
            target = loop or asyncio.get_running_loop()
        except RuntimeError as error:
            raise RuntimeError(
                f"{MODULE}: loop: install must run inside the event loop or be given one"
            ) from error

        upstream = self._upstream or _session_send_of(client)

        def before_send(request: Any, **_: Any) -> Any:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run_coroutine_threadsafe(
                    self._mediate(ctx, request, upstream), target
                ).result()
            raise RuntimeError(
                f"{MODULE}: thread: call boto3 from a worker thread such as asyncio.to_thread"
            )

        client.meta.events.register(BEFORE_SEND_EVENT, before_send)
        return client

    async def _mediate(
        self, ctx: MediatedContext, request: Any, upstream: Send | None = None
    ) -> Any:
        token = uuid.uuid4().hex
        described = _described(token, request)
        self._pending[token] = (request, upstream or self._upstream or URLLib3Session().send)
        try:
            reply = await ctx.invoke(*self.route, described)
        finally:
            self._pending.pop(token, None)
        return AWSResponse(
            request.url,
            reply["status"],
            {name: value for name, value in reply["headers"]},
            _ReplayedBody(base64.b64decode(reply["body"])),
        )

    async def _send(self, content: bytes, operation: Operation) -> bytes:
        described = json.loads(content)
        pending = self._pending.get(described["token"])
        if pending is None:
            raise RequestRefused(f"{MODULE}: request: no pending request for this operation")
        request, upstream = pending
        if self._inspect is not None:
            self._inspect(described)
        response = await asyncio.to_thread(upstream, request)
        body = await asyncio.to_thread(lambda: response.content)
        reply = {
            "status": response.status_code,
            "headers": [[name, value] for name, value in response.headers.items()],
            "body": base64.b64encode(body).decode("ascii"),
        }
        return json.dumps(reply).encode("utf-8")
