import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Any

import httpx2

from tystio.agent.bridge.contract import Inspect
from tystio.agent.bridge.proxy import ProxyEndpoint, model_proxy
from tystio.agent.bridge.transport import MediatedHttp
from tystio.agent.sdk import Context, Runtime

API = "https://api.anthropic.com"
REAL_KEY = "sk-real-upstream-key"

Answer = Callable[[httpx2.Request], httpx2.Response]


def json_reply(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json={"ok": True}, headers={"request-id": "req_1"})


class Upstream:
    def __init__(self, answer: Answer = json_reply) -> None:
        self.requests: list[httpx2.Request] = []
        self._answer = answer

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self._answer(request)

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)


class Inspections:
    def __init__(self, judge: Inspect | None = None) -> None:
        self.described: list[dict[str, Any]] = []
        self._judge = judge

    def __call__(self, described: Any) -> None:
        self.described.append(dict(described))
        if self._judge is not None:
            self._judge(described)


class Wiretap:
    def __init__(self, seam: Any) -> None:
        self.route = seam.route
        self.contents: list[bytes] = []
        self._adapter = seam.adapter

    async def adapter(self, content: bytes, operation: Any) -> bytes:
        self.contents.append(content)
        reply: bytes = await self._adapter(content, operation)
        return reply


def seam_for(
    upstream: Upstream,
    *,
    origins: Sequence[str] = (API,),
    inspect: Inspect | None = None,
    resource: str = "llm",
) -> MediatedHttp:
    return MediatedHttp(
        resource, origins=origins, transport=upstream.transport(), inspect=inspect, kind="model"
    )


@asynccontextmanager
async def running(*providers: Any, **options: Any) -> AsyncIterator[Context]:
    runtime = Runtime.development(providers=list(providers), **options)
    async with runtime.run("run-1") as ctx:
        yield ctx


@asynccontextmanager
async def proxied(seam: MediatedHttp, **limits: Any) -> AsyncIterator[ProxyEndpoint]:
    async with running(seam) as ctx:
        async with model_proxy(seam, ctx, api_key=REAL_KEY, **limits) as endpoint:
            yield endpoint


async def open_raw(endpoint: ProxyEndpoint) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    host, port = endpoint.base_url.removeprefix("http://").split(":")
    return await asyncio.open_connection(host, int(port))


async def raw_exchange(endpoint: ProxyEndpoint, data: bytes, *, eof: bool = True) -> bytes:
    reader, writer = await open_raw(endpoint)
    writer.write(data)
    await writer.drain()
    if eof:
        writer.write_eof()
    answer = await asyncio.wait_for(reader.read(), timeout=5)
    writer.close()
    await writer.wait_closed()
    return answer


def raw_request(
    token: str, *lines: str, body: bytes = b"", start: str = "POST /v1/messages HTTP/1.1"
) -> bytes:
    head = [start, "host: 127.0.0.1", f"x-api-key: {token}", *lines]
    return ("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body
