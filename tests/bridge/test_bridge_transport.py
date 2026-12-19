import asyncio
import base64
import gc
import gzip
import json
import threading
import warnings
from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

import httpx
import httpx2
import pytest

from bridge_fakes import API, Inspections, Upstream, Wiretap, running, seam_for
from tystio.agent.bridge.contract import HTTP_ACTION, RequestRefused, header_bytes
from tystio.agent.bridge.transport import (
    EnvironmentTransport,
    MediatedHttp,
    _described,
    _LoopTransports,
    origin_of,
)
from tystio.agent.bridge.transport_httpx import HttpxBridge
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.platform.ids import CountingIds, ids_from


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://API.Anthropic.com/v1/messages?x=1", "https://api.anthropic.com:443"),
        ("http://localhost/x", "http://localhost:80"),
        ("http://localhost:8080", "http://localhost:8080"),
        (httpx2.URL("HTTPS://h:9/p"), "https://h:9"),
        ("http://h:0/x", "http://h:0"),
        ("http://[::1]:8080/x", "http://[::1]:8080"),
        ("http://bücher.example/x", "http://xn--bcher-kva.example:80"),
    ],
)
def test_an_origin_is_scheme_host_and_explicit_port(url: Any, origin: str) -> None:
    assert origin_of(url) == origin


@pytest.mark.parametrize("url", ["ftp://host/x", "/relative/path", "mailto:a@b.c"])
def test_an_origin_needs_an_absolute_http_url(url: str) -> None:
    with pytest.raises(ValueError, match=r"^bridge/transport.py: origin: "):
        origin_of(url)


@pytest.mark.parametrize(
    "origin",
    ["https://user@api.anthropic.com", "https://api.anthropic.com/#frag", "https://h?q=1"],
)
def test_an_origin_must_be_bare(origin: str) -> None:
    with pytest.raises(ValueError, match="must be scheme://host"):
        MediatedHttp("llm", origins=[origin], kind="model")


def test_a_seam_needs_a_resource() -> None:
    with pytest.raises(ValueError, match=r"^bridge/transport.py: resource: must be a non-empty"):
        MediatedHttp("", origins=[API], kind="model")


def test_allows_is_false_for_urls_that_are_not_http() -> None:
    seam = MediatedHttp("llm", origins=[API, "http://localhost:8080"], kind="model")
    assert seam.allows("http://LOCALHOST:8080/v1")
    assert not seam.allows("http://localhost/v1")
    assert not seam.allows("ftp://api.anthropic.com/")
    assert not seam.allows("not a url")
    assert seam.origins == frozenset({"https://api.anthropic.com:443", "http://localhost:8080"})
    assert seam.route == (OperationKind.MODEL_CALL, "llm", HTTP_ACTION)


def test_the_description_names_origin_path_betas_query_and_body() -> None:
    request = httpx2.Request(
        "POST",
        f"{API}/v1/messages?beta=true&empty=&x=%2F",
        headers=[
            ("anthropic-beta", "b-2, a-1"),
            ("anthropic-beta", " c-3 ,,"),
            ("x-api-key", "secret"),
        ],
        content=b'{"model": "m"}',
    )
    assert _described("tok", request) == {
        "token": "tok",
        "origin": "https://api.anthropic.com:443",
        "method": "POST",
        "path": "/v1/messages",
        "betas": ["a-1", "b-2", "c-3"],
        "body": {"model": "m"},
        "query": [["beta", "true"], ["empty", ""], ["x", "/"]],
    }


def test_a_description_keeps_the_raw_path_and_an_empty_body_is_none() -> None:
    request = httpx2.Request("GET", f"{API}/v1/models/a%2Fb")
    described = _described("t", request)
    assert described["path"] == "/v1/models/a%2Fb"
    assert described["body"] is None
    assert described["betas"] == []
    assert described["query"] == []


def test_an_unusual_scheme_is_still_described() -> None:
    described = _described("t", httpx2.Request("GET", "ws://socket.example:9/x"))
    assert described["origin"] == "ws://socket.example:9"


@pytest.mark.parametrize(
    "body", [b"not json", b'{"a": 1, "a": 2}', b'{"x": NaN}', b"\xff\xfe"], ids=repr
)
async def test_a_body_that_is_not_strict_json_never_leaves(body: bytes) -> None:
    upstream = Upstream()
    seam = seam_for(upstream)
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            with pytest.raises(RequestRefused, match=r"^bridge/transport.py: body: only JSON"):
                await client.post(f"{API}/v1/messages", content=body)
    assert upstream.requests == []
    assert seam._pending._held == {}


async def test_a_mediated_request_is_inspected_then_forwarded_unchanged() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            response = await client.post(
                f"{API}/v1/messages?beta=true",
                json={"model": "m"},
                headers={"x-api-key": "secret", "anthropic-beta": "files-api"},
            )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert response.headers["request-id"] == "req_1"
    [described] = inspections.described
    assert {key: value for key, value in described.items() if key != "token"} == {
        "origin": "https://api.anthropic.com:443",
        "method": "POST",
        "path": "/v1/messages",
        "betas": ["files-api"],
        "body": {"model": "m"},
        "query": [["beta", "true"]],
    }
    assert len(described["token"]) == 32
    [sent] = upstream.requests
    assert str(sent.url) == f"{API}/v1/messages?beta=true"
    assert sent.headers["x-api-key"] == "secret"
    assert json.loads(sent.content) == {"model": "m"}
    assert seam._pending._held == {}


async def test_request_tokens_stay_secret_when_identifiers_are_counted() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    with ids_from(CountingIds(prefix="id")):
        async with running(seam) as ctx:
            async with seam.client(ctx) as client:
                await client.post(f"{API}/v1/messages", json={"model": "m"})
                await client.post(f"{API}/v1/messages", json={"model": "n"})
    first, second = (described["token"] for described in inspections.described)
    assert first != second
    assert not first.startswith("id")
    assert len(first) == len(second) == 32
    int(first, 16)


async def test_an_inspector_refusal_stops_the_request_before_upstream() -> None:
    def refuse(described: Any) -> None:
        raise RequestRefused("test: body: nope")

    upstream = Upstream()
    seam = seam_for(upstream, inspect=Inspections(refuse))
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            with pytest.raises(RequestRefused, match="test: body: nope"):
                await client.post(f"{API}/v1/messages", json={})
    assert upstream.requests == []
    assert seam._pending._held == {}


async def test_a_request_to_another_origin_is_refused_before_inspection() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            with pytest.raises(
                RequestRefused,
                match=r"^bridge/transport.py: origin: https://evil.example is not an allowed",
            ):
                await client.get("https://evil.example/v1/models")
    assert inspections.described == []
    assert upstream.requests == []


async def test_an_operation_without_a_pending_request_is_refused() -> None:
    seam = MediatedHttp("llm", origins=[API], transport=Upstream().transport(), kind="model")
    content = json.dumps({"token": "nobody"}).encode()
    with pytest.raises(RequestRefused, match="no pending request for this operation"):
        await seam.adapter(content, cast(Any, None))


async def test_a_direct_adapter_call_returns_status_headers_and_base64_body() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            201,
            content=gzip.compress(b'{"done": true}'),
            headers=[
                ("content-encoding", "gzip"),
                ("x-multi", "1"),
                ("x-multi", "2"),
                ("Transfer-Encoding", "chunked"),
            ],
        )

    seam = MediatedHttp("llm", origins=[API], transport=Upstream(answer).transport(), kind="model")
    seam._pending._held["t"] = httpx2.Request("POST", f"{API}/v1/messages", content=b"{}")
    reply = json.loads(await seam.adapter(json.dumps({"token": "t"}).encode(), cast(Any, None)))
    assert reply["status"] == 201
    assert reply["headers"] == [["x-multi", "1"], ["x-multi", "2"]]
    assert base64.b64decode(reply["body"]) == b'{"done": true}'


async def test_a_compressed_answer_reaches_the_client_decoded_without_its_encoding() -> None:
    payload = json.dumps({"text": "x" * 500}).encode()

    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, content=gzip.compress(payload), headers={"content-encoding": "gzip"}
        )

    seam = seam_for(Upstream(answer))
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            response = await client.get(f"{API}/v1/models")
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(payload))
    assert response.content == payload


class Closing(httpx2.AsyncBaseTransport):
    def __init__(self, name: str, log: list[str]) -> None:
        self.name, self.log = name, log

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.log.append(f"{self.name} {request.url.host}")
        return httpx2.Response(204)

    async def aclose(self) -> None:
        self.log.append(f"close {self.name}")


def clear_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)


def test_without_proxy_settings_the_direct_transport_is_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_proxies(monkeypatch)
    transport = _LoopTransports()
    assert transport.choose(httpx2.URL(f"{API}/v1")) is transport.direct
    assert transport.proxied == {}


def test_an_all_proxy_is_used_and_cached_per_proxy_url(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_proxies(monkeypatch)
    monkeypatch.setenv("ALL_PROXY", "http://all.internal:3128")
    monkeypatch.setenv("all_proxy", "http://all.internal:3128")
    transport = _LoopTransports()
    first = transport.choose(httpx2.URL(f"{API}/v1"))
    second = transport.choose(httpx2.URL("http://other.example/v1"))
    assert first is second is not transport.direct
    assert list(transport.proxied) == ["http://all.internal:3128"]


async def test_the_environment_transport_delegates_and_closes_everything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_proxies(monkeypatch)
    log: list[str] = []
    transport = EnvironmentTransport()
    pair = await transport._pair()
    await pair.direct.aclose()
    pair.direct = cast(Any, Closing("direct", log))
    pair.proxied = cast(Any, {"http://p:1": Closing("proxied", log)})
    response = await transport.handle_async_request(httpx2.Request("GET", f"{API}/v1"))
    await transport.aclose()
    await transport.aclose()
    assert response.status_code == 204
    assert log == ["direct api.anthropic.com", "close direct", "close proxied"]
    assert await transport._pair() is not pair


async def test_the_seam_uses_the_environment_transport_by_default() -> None:
    seam = MediatedHttp("llm", origins=[API], kind="model")
    assert isinstance(seam._upstream, EnvironmentTransport)
    await seam._upstream.aclose()


async def test_an_httpx_client_is_mediated_through_the_bridge() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    async with running(seam) as ctx:
        bridge = HttpxBridge(seam, ctx)
        assert isinstance(bridge, HttpxBridge)
        async with httpx.AsyncClient(transport=bridge, timeout=5) as client:
            response = await client.post(
                f"{API}/v1/messages?stream=1",
                json={"model": "m"},
                headers={"x-api-key": "secret", "anthropic-beta": "b1"},
            )
        assert bridge._client.is_closed
    assert isinstance(response, httpx.Response)
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert response.headers["request-id"] == "req_1"
    assert response.request.url == f"{API}/v1/messages?stream=1"
    [sent] = upstream.requests
    assert sent.method == "POST"
    assert sent.headers["x-api-key"] == "secret"
    assert json.loads(sent.content) == {"model": "m"}
    assert sent.extensions["timeout"] == {"connect": 5, "read": 5, "write": 5, "pool": 5}
    [described] = inspections.described
    assert described["betas"] == ["b1"]
    assert described["query"] == [["stream", "1"]]


async def test_a_bare_httpx_request_gets_the_default_timeout() -> None:
    upstream = Upstream()
    seam = seam_for(upstream)
    async with running(seam) as ctx:
        bridge = HttpxBridge(seam, ctx)
        response = await bridge.handle_async_request(
            httpx.Request("POST", f"{API}/v1/messages", json={})
        )
        await bridge.aclose()
    assert response.status_code == 200
    assert upstream.requests[0].extensions["timeout"] == dict.fromkeys(
        ("connect", "read", "write", "pool"), 600.0
    )


async def test_an_httpx_request_to_another_origin_is_refused() -> None:
    upstream = Upstream()
    seam = seam_for(upstream)
    async with running(seam) as ctx:
        async with httpx.AsyncClient(transport=HttpxBridge(seam, ctx)) as client:
            with pytest.raises(RequestRefused, match="origin"):
                await client.get("https://evil.example/v1/models")
    assert upstream.requests == []


class KeepAlive(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format: str, *args: object) -> None:
        return


@contextmanager
def keep_alive_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), KeepAlive)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


def request_handlers() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.endswith("(process_request_thread)")]


def fetcher(transport: EnvironmentTransport, url: str) -> Callable[[], Coroutine[Any, Any, int]]:
    async def fetch() -> int:
        response = await transport.handle_async_request(httpx2.Request("GET", url))
        await response.aread()
        await response.aclose()
        return response.status_code

    return fetch


def test_each_event_loop_gets_its_own_connection_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_proxies(monkeypatch)
    held = [EnvironmentTransport()]
    with keep_alive_server() as url:
        try:
            fetch = fetcher(held[0], url)
            assert [asyncio.run(fetch()) for _ in range(3)] == [200, 200, 200]
            asyncio.run(held[0].aclose())
        finally:
            held.clear()
            gc.collect()
    handlers = request_handlers()
    for handler in handlers:
        handler.join(timeout=5)
    assert not any(handler.is_alive() for handler in handlers)


def test_each_loops_transports_are_closed_when_that_loop_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_proxies(monkeypatch)
    closed: list[httpx2.AsyncHTTPTransport] = []
    real_aclose = httpx2.AsyncHTTPTransport.aclose

    async def counted(self: httpx2.AsyncHTTPTransport) -> None:
        closed.append(self)
        await real_aclose(self)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "aclose", counted)
    transport = EnvironmentTransport()
    with warnings.catch_warnings(record=True) as caught, keep_alive_server() as url:
        warnings.simplefilter("always", ResourceWarning)
        fetch = fetcher(transport, url)
        assert [asyncio.run(fetch()) for _ in range(2)] == [200, 200]
        assert len(closed) == 2 and closed[0] is not closed[1]
        gc.collect()
        assert len(transport._pairs) == 0
    assert [w for w in caught if issubclass(w.category, ResourceWarning)] == []


@pytest.mark.parametrize(
    ("kind", "operation"),
    [("model", OperationKind.MODEL_CALL), ("service", OperationKind.SERVICE_CALL)],
)
def test_a_provider_is_audited_as_the_kind_it_was_registered_with(
    kind: Any, operation: OperationKind
) -> None:
    provider = MediatedHttp("p", origins=[API], kind=kind)
    assert provider.route == (operation, "p", HTTP_ACTION)


@pytest.mark.parametrize("kind", ["tool", "", "MODEL"])
def test_a_provider_kind_other_than_model_or_service_is_refused(kind: Any) -> None:
    with pytest.raises(ValueError, match="kind: .* must be 'model' for a model API"):
        MediatedHttp("p", origins=[API], kind=kind)


def test_service_calls_disclose_data_like_model_calls() -> None:
    from tystio.agent.sdk.security.validation import DISCLOSURE_KINDS

    assert OperationKind.SERVICE_CALL in DISCLOSURE_KINDS
    assert OperationKind.MODEL_CALL in DISCLOSURE_KINDS


@pytest.mark.parametrize(
    ("host", "bypassed"),
    [
        ("a.corp.example", True),
        ("corp.example", True),
        ("x.svc.local", True),
        ("svc.local", True),
        ("notsvc.local", False),
        ("10.2.3.4", True),
        ("11.0.0.1", False),
        ("[::1]", True),
        ("[::2]", False),
        ("localhost", True),
        ("bücher.example", True),
        ("other.com", False),
    ],
)
def test_no_proxy_reads_suffixes_wildcards_networks_and_addresses(
    monkeypatch: pytest.MonkeyPatch, host: str, bypassed: bool
) -> None:
    listed = ".corp.example,*.svc.local,10.0.0.0/8,localhost,[::1],xn--bcher-kva.example"
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.setenv("NO_PROXY", listed)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.internal:3128")
    transport = _LoopTransports()
    direct = transport.choose(httpx2.URL(f"https://{host}/x")) is transport.direct
    assert direct is bypassed


async def test_the_mediated_content_of_one_request_is_the_same_every_time() -> None:
    upstream, inspections = Upstream(), Inspections()
    seam = seam_for(upstream, inspect=inspections)
    tap = Wiretap(seam)
    async with running(tap) as ctx:
        async with seam.client(ctx) as client:
            for _ in range(2):
                await client.post(f"{API}/v1/messages?beta=true", json={"model": "m"})
    first, second = tap.contents
    assert first == second
    assert json.loads(first) == {
        "origin": "https://api.anthropic.com:443",
        "method": "POST",
        "path": "/v1/messages",
        "betas": [],
        "body": {"model": "m"},
        "query": [["beta", "true"]],
    }
    tokens = [described["token"] for described in inspections.described]
    assert len(set(tokens)) == 2
    assert all(token.encode() not in first for token in tokens)
    assert len(upstream.requests) == 2
    assert seam._pending._held == {}


async def test_the_held_request_is_sent_whatever_token_the_content_names() -> None:
    upstream = Upstream()
    seam = seam_for(upstream)
    seam._pending._held["other"] = httpx2.Request("POST", f"{API}/v1/other", content=b"{}")

    class Forged:
        route = seam.route

        async def adapter(self, content: bytes, operation: Any) -> bytes:
            forged = json.dumps({**json.loads(content), "token": "other"}).encode()
            reply: bytes = await seam.adapter(forged, operation)
            return reply

    async with running(Forged()) as ctx:
        async with seam.client(ctx) as client:
            await client.post(f"{API}/v1/messages", json={"model": "m"})
    assert [sent.url.path for sent in upstream.requests] == ["/v1/messages"]


async def test_an_adapter_content_that_is_not_an_object_has_no_pending_request() -> None:
    seam = MediatedHttp("llm", origins=[API], transport=Upstream().transport(), kind="model")
    for content in (b"[]", b'{"token": 7}', b"{}"):
        with pytest.raises(RequestRefused, match="no pending request for this operation"):
            await seam.adapter(content, cast(Any, None))


@pytest.mark.parametrize(
    "value",
    ["caf\u00e9".encode(), "\ud55c\uae00".encode(), b"caf\xe9", b"plain"],
)
async def test_a_reply_header_reaches_the_client_with_the_bytes_the_upstream_sent(
    value: bytes,
) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"{}", headers=[(b"X-Title", value)])

    upstream = Upstream(answer)
    seam = seam_for(upstream)
    async with running(seam) as ctx:
        async with seam.client(ctx) as client:
            response = await client.post(f"{API}/v1/messages", json={})
        bridged = await HttpxBridge(seam, ctx).handle_async_request(
            httpx.Request("POST", f"{API}/v1/messages", json={})
        )
    assert (b"x-title", value) in response.headers.raw
    assert (b"x-title", value) in bridged.headers.raw
    assert len(upstream.requests) == 2


async def test_a_request_header_outside_ascii_passes_the_httpx_bridge_unchanged() -> None:
    upstream = Upstream()
    seam = seam_for(upstream)
    async with running(seam) as ctx:
        await HttpxBridge(seam, ctx).handle_async_request(
            httpx.Request("POST", f"{API}/v1/messages", json={}, headers=[(b"x-note", b"caf\xe9")])
        )
    [sent] = upstream.requests
    assert (b"x-note", b"caf\xe9") in sent.headers.raw


def test_a_recorded_header_outside_latin_1_is_sent_as_utf_8() -> None:
    assert header_bytes([["x-title", "\ud55c\uae00"], ["x-a", "caf\u00e9"]]) == [
        (b"x-title", "\ud55c\uae00".encode()),
        (b"x-a", b"caf\xe9"),
    ]


class FailingClose(httpx2.AsyncBaseTransport):
    def __init__(self, log: list[str], name: str, failure: BaseException | None = None) -> None:
        self.log = log
        self.name = name
        self.failure = failure

    async def aclose(self) -> None:
        self.log.append(self.name)
        if self.failure is not None:
            raise self.failure


@pytest.mark.parametrize("failure", [OSError("socket stuck"), asyncio.CancelledError()])
async def test_a_transport_that_fails_to_close_does_not_leave_the_others_open(
    failure: BaseException,
) -> None:
    log: list[str] = []
    transports = _LoopTransports()
    await transports.direct.aclose()
    transports.direct = FailingClose(log, "direct", failure)  # type: ignore[assignment]
    transports.proxied = {
        "http://a.internal": FailingClose(log, "a"),  # type: ignore[dict-item]
        "http://b.internal": FailingClose(log, "b"),  # type: ignore[dict-item]
    }
    with pytest.raises(type(failure)):
        await transports.aclose()
    assert log == ["direct", "a", "b"]
