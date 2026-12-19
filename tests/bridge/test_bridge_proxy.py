import asyncio
import json
from typing import Any

import httpx2
import pytest

from bridge_fakes import (
    API,
    REAL_KEY,
    Upstream,
    open_raw,
    proxied,
    raw_exchange,
    raw_request,
    running,
    seam_for,
)
from tystio.agent.bridge.contract import RequestRefused
from tystio.agent.bridge.proxy import model_proxy
from tystio.agent.bridge.transport import MediatedHttp

BODY = {"model": "m", "max_tokens": 1, "messages": []}
PAYLOAD = json.dumps(BODY).encode()


def error_of(answer: bytes) -> dict[str, Any]:
    head, _, body = answer.partition(b"\r\n\r\n")
    return dict(json.loads(body)["error"])


async def test_a_request_is_forwarded_with_the_real_key_and_without_client_credentials() -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        assert endpoint.token != REAL_KEY
        assert endpoint.environment == {
            "ANTHROPIC_BASE_URL": endpoint.base_url,
            "ANTHROPIC_API_KEY": endpoint.token,
        }
        async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
            response = await client.post(
                "/v1/messages?beta=true",
                content=PAYLOAD,
                headers={
                    "x-api-key": endpoint.token,
                    "authorization": "Bearer leaked",
                    "accept-encoding": "gzip",
                    "connection": "keep-alive, x-hop",
                    "x-hop": "dropped",
                    "proxy-authorization": "Basic x",
                    "anthropic-version": "2023-06-01",
                },
            )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert response.headers["request-id"] == "req_1"
    [sent] = upstream.requests
    assert str(sent.url) == f"{API}/v1/messages?beta=true"
    assert sent.headers.get_list("x-api-key") == [REAL_KEY]
    assert sent.headers["accept-encoding"] == "identity"
    assert sent.headers["anthropic-version"] == "2023-06-01"
    for dropped in ("authorization", "x-hop", "proxy-authorization"):
        assert dropped not in sent.headers
    assert endpoint.token not in json.dumps(sent.headers.multi_items())
    assert json.loads(sent.content) == BODY


async def test_upstream_hop_by_hop_and_encoding_headers_are_not_returned() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            content=b"{}",
            headers=[("keep-alive", "timeout=5"), ("upgrade", "h2c"), ("x-kept", "yes")],
        )

    async with proxied(seam_for(Upstream(answer))) as endpoint:
        answer_bytes = await raw_exchange(
            endpoint,
            raw_request(
                endpoint.token, f"content-length: {len(PAYLOAD)}", "connection: close", body=PAYLOAD
            ),
        )
    head, _, body = answer_bytes.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    assert lines[0] == "HTTP/1.1 200 OK"
    assert sorted(lines[1:]) == ["connection: close", "content-length: 2", "x-kept: yes"]
    assert body == b"{}"


async def test_a_mediation_refusal_is_a_permission_error() -> None:
    def refuse(described: Any) -> None:
        raise RequestRefused("test: body: not this one")

    upstream = Upstream()
    async with proxied(seam_for(upstream, inspect=refuse)) as endpoint:
        async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
            response = await client.post(
                "/v1/messages", content=PAYLOAD, headers={"x-api-key": endpoint.token}
            )
    assert response.status_code == 403
    assert response.json() == {
        "type": "error",
        "error": {
            "type": "permission_error",
            "message": "bridge/proxy.py: request: refused by mediation: test: body: not this one",
        },
    }
    assert upstream.requests == []


async def test_a_model_call_with_no_provider_is_a_permission_error() -> None:
    upstream = Upstream()
    seam = seam_for(upstream)
    async with running() as ctx:
        async with model_proxy(seam, ctx, api_key=REAL_KEY) as endpoint:
            async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
                response = await client.post(
                    "/v1/messages", content=PAYLOAD, headers={"x-api-key": endpoint.token}
                )
    assert response.status_code == 403
    assert response.json()["error"]["message"].endswith("unregistered_operation")
    assert upstream.requests == []


async def test_an_upstream_failure_is_a_bad_gateway() -> None:
    def broken(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    async with proxied(seam_for(Upstream(broken))) as endpoint:
        async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
            response = await client.post(
                "/v1/messages", content=PAYLOAD, headers={"x-api-key": endpoint.token}
            )
    assert response.status_code == 502
    assert response.json()["error"] == {
        "type": "api_error",
        "message": "bridge/proxy.py: request: upstream call failed (ReadTimeout)",
    }


@pytest.mark.parametrize(
    "credentials",
    [[], ["x-api-key: wrong"], ["x-api-key: {token}", "x-api-key: {token}"]],
    ids=["none", "wrong", "twice"],
)
async def test_a_request_without_exactly_one_proxy_token_is_unauthorized(
    credentials: list[str],
) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        lines = [line.format(token=endpoint.token) for line in credentials]
        head = ["POST /v1/messages HTTP/1.1", "host: x", "content-length: 2", *lines]
        answer = await raw_exchange(endpoint, ("\r\n".join(head) + "\r\n\r\n{}").encode())
    assert answer.startswith(b"HTTP/1.1 401 Unauthorized\r\n")
    assert b"connection: close" in answer
    assert error_of(answer) == {
        "type": "authentication_error",
        "message": "bridge/proxy.py: request: x-api-key must carry this proxy's token",
    }
    assert upstream.requests == []


async def test_keep_alive_serves_several_requests_and_chunked_bodies() -> None:
    upstream = Upstream()
    chunked = b"%x;name=v\r\n%s\r\n0\r\ntrailer: 1\r\n\r\n" % (len(PAYLOAD), PAYLOAD)
    async with proxied(seam_for(upstream)) as endpoint:
        first = raw_request(endpoint.token, "transfer-encoding: chunked", body=chunked)
        get = raw_request(endpoint.token, start="GET /v1/models HTTP/1.1")
        last = raw_request(
            endpoint.token, f"content-length: {len(PAYLOAD)}", "connection: close", body=PAYLOAD
        )
        answer = await raw_exchange(endpoint, first + get + last, eof=False)
    assert answer.count(b"HTTP/1.1 200 OK\r\n") == 3
    assert answer.count(b"connection: keep-alive\r\n") == 2
    assert answer.count(b"connection: close\r\n") == 1
    assert [(request.method, request.url.path) for request in upstream.requests] == [
        ("POST", "/v1/messages"),
        ("GET", "/v1/models"),
        ("POST", "/v1/messages"),
    ]
    assert [request.content for request in upstream.requests] == [PAYLOAD, b"", PAYLOAD]


async def test_a_head_request_is_forwarded_as_head() -> None:
    def empty(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, headers={"x-a": "1"})

    upstream = Upstream(empty)
    async with proxied(seam_for(upstream)) as endpoint:
        async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
            response = await client.head("/v1/models", headers={"x-api-key": endpoint.token})
    assert response.status_code == 200
    assert response.headers["x-a"] == "1"
    assert [request.method for request in upstream.requests] == ["HEAD"]


@pytest.mark.parametrize(
    ("start", "status", "message"),
    [
        ("CONNECT api.anthropic.com:443 HTTP/1.1", b"400", "only origin-form targets"),
        ("POST https://evil.example/v1/messages HTTP/1.1", b"400", "only origin-form targets"),
        ("POST /v1/messages HTTP/1.0", b"505", "only HTTP/1.1"),
        ("POST /v1/messages HTTP/2", b"400", "request head is not valid HTTP/1.1"),
        ("POST  /v1/messages HTTP/1.1", b"400", "request head is not valid HTTP/1.1"),
    ],
    ids=["connect", "absolute_form", "http_1_0", "http_2", "double_space"],
)
async def test_only_origin_form_http_1_1_is_served(start: str, status: bytes, message: str) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        answer = await raw_exchange(
            endpoint, raw_request(endpoint.token, "content-length: 2", body=b"{}", start=start)
        )
    assert answer.startswith(b"HTTP/1.1 " + status)
    assert error_of(answer)["message"].startswith("bridge/proxy.py: request: " + message)
    assert upstream.requests == []


@pytest.mark.parametrize(
    ("lines", "body", "status", "kind"),
    [
        (["transfer-encoding: chunked, gzip"], b"", b"501", "invalid_request_error"),
        (["content-length: 2", "content-length: 3"], b"{}", b"400", "invalid_request_error"),
        (["content-length: -1"], b"", b"400", "invalid_request_error"),
        (["content-length: 33554433"], b"", b"413", "request_too_large"),
        (
            ["content-length: 2", "content-encoding: identity, br"],
            b"{}",
            b"415",
            "invalid_request_error",
        ),
        ([" folded: header"], b"", b"400", "invalid_request_error"),
        (["name : value"], b"", b"400", "invalid_request_error"),
        ([": no name"], b"", b"400", "invalid_request_error"),
        (["transfer-encoding: chunked"], b"\r\n", b"400", "invalid_request_error"),
        (["transfer-encoding: chunked"], b"2\r\n{}", b"400", "invalid_request_error"),
        (["transfer-encoding: chunked"], b"2\r\n{}XX0\r\n\r\n", b"400", "invalid_request_error"),
        (
            ["transfer-encoding: chunked"],
            b"2000001\r\n" + b"a" * 0x2000001,
            b"413",
            "request_too_large",
        ),
        (["transfer-encoding: chunked", "content-length: 5"], b"", b"400", "invalid_request_error"),
        (["content-length: 5", "transfer-encoding: chunked"], b"", b"400", "invalid_request_error"),
        (["transfer-encoding: identity"], b"", b"501", "invalid_request_error"),
        (["content-length: 1x"], b"", b"400", "invalid_request_error"),
        (["x-bad\x01: value"], b"", b"400", "invalid_request_error"),
        (["content-length: 2", "expect: 100-continue"], b"{}", b"417", "invalid_request_error"),
        ([f"x-padding: {'a' * 65536}"], b"", b"431", "invalid_request_error"),
    ],
    ids=[
        "chunked_then_gzip",
        "two_lengths",
        "negative_length",
        "one_byte_too_large",
        "brotli",
        "folded_header",
        "space_before_colon",
        "empty_name",
        "empty_chunk_size",
        "chunk_cut_off",
        "chunk_without_crlf",
        "chunk_too_large",
        "length_and_chunked",
        "chunked_and_length",
        "identity_coding",
        "length_not_a_number",
        "control_byte_in_name",
        "expect",
        "head_too_large",
    ],
)
async def test_malformed_or_unsupported_bodies_are_rejected(
    lines: list[str], body: bytes, status: bytes, kind: str
) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        answer = await raw_exchange(endpoint, raw_request(endpoint.token, *lines, body=body))
    assert answer.startswith(b"HTTP/1.1 " + status)
    assert error_of(answer)["type"] == kind
    assert upstream.requests == []


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"POST /v1/messages HTTP/1.1\r\ncontent-length: 0\r\n\r\n", "request head is not"),
        (b"\r\n" * 9 + b"GET / HTTP/1.1\r\n\r\n", "too many line breaks"),
        (b"GET / HTTP/1.1\r\nhost: x\r\nx-a: 1\r\n\tfolded\r\n\r\n", "folded header lines"),
    ],
    ids=["no_host", "line_breaks", "tab_fold"],
)
async def test_requests_h11_would_take_or_cannot_frame_are_rejected(
    data: bytes, message: str
) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        answer = await raw_exchange(endpoint, data)
    assert answer.startswith(b"HTTP/1.1 400")
    assert error_of(answer)["message"].startswith("bridge/proxy.py: request: " + message)
    assert upstream.requests == []


async def test_a_head_that_never_ends_is_cut_off_at_64_kib() -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        answer = await raw_exchange(endpoint, raw_request(endpoint.token)[:-2] + b"x-a: " * 20000)
    assert answer.startswith(b"HTTP/1.1 431")
    assert error_of(answer)["message"].endswith("request head is larger than 65536 bytes")


@pytest.mark.parametrize("size", [65536, 65537])
async def test_a_head_is_held_to_64_kib_however_it_arrives(size: int) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        bare = len(raw_request(endpoint.token, "x-padding: "))
        request = raw_request(endpoint.token, "x-padding: " + "a" * (size - bare))
        assert len(request) == size
        answer = await raw_exchange(endpoint, request + b"GET")
    if size == 65536:
        assert answer.startswith(b"HTTP/1.1 200 OK")
        assert len(upstream.requests) == 1
    else:
        assert answer.startswith(b"HTTP/1.1 431")
        assert upstream.requests == []


async def test_identity_content_encoding_is_accepted() -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream)) as endpoint:
        answer = await raw_exchange(
            endpoint,
            raw_request(
                endpoint.token, "content-length: 2", "content-encoding: identity", body=b"{}"
            ),
        )
    assert answer.startswith(b"HTTP/1.1 200 OK")
    assert upstream.requests[0].content == b"{}"


async def test_a_connection_closed_before_any_request_gets_no_answer() -> None:
    async with proxied(seam_for(Upstream())) as endpoint:
        assert await raw_exchange(endpoint, b"") == b""
        assert await raw_exchange(endpoint, b"\r\n") == b""


@pytest.mark.parametrize("data", [b"P", b"POST /v1/messages HTTP/1.1\r\nhost: x"])
async def test_a_head_cut_off_by_the_client_is_rejected(data: bytes) -> None:
    async with proxied(seam_for(Upstream())) as endpoint:
        answer = await raw_exchange(endpoint, data)
    assert answer.startswith(b"HTTP/1.1 400 Bad Request\r\n")
    assert error_of(answer)["message"] == (
        "bridge/proxy.py: request: connection closed inside the request head"
    )


async def test_an_upstream_status_without_a_standard_phrase_is_passed_through() -> None:
    def overloaded(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(529, json={"type": "error"})

    async with proxied(seam_for(Upstream(overloaded))) as endpoint:
        answer = await raw_exchange(
            endpoint,
            raw_request(endpoint.token, "content-length: 2", "connection: close", body=b"{}"),
        )
    assert answer.startswith(b"HTTP/1.1 529\r\n")


async def test_an_idle_keep_alive_connection_is_closed_after_the_read_timeout() -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream), read_timeout=0.2) as endpoint:
        reader, writer = await open_raw(endpoint)
        writer.write(raw_request(endpoint.token, "content-length: 2", body=b"{}"))
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), timeout=5)
        writer.close()
    assert answer.startswith(b"HTTP/1.1 200 OK")
    assert answer.endswith(b'connection: keep-alive\r\n\r\n{"ok":true}')
    assert len(upstream.requests) == 1


@pytest.mark.parametrize(
    ("data", "what"),
    [(b"POST /v1/messages HTTP/1.1\r\n", "request head"), (None, "request body")],
)
async def test_a_slow_client_is_timed_out(data: bytes | None, what: str) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream), read_timeout=0.2) as endpoint:
        reader, writer = await open_raw(endpoint)
        sent = data or raw_request(endpoint.token, "content-length: 10", body=b"{")
        writer.write(sent)
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), timeout=5)
        writer.close()
    assert answer.startswith(b"HTTP/1.1 408")
    assert error_of(answer)["message"] == (
        f"bridge/proxy.py: request: {what} was not received within 0.2 seconds"
    )
    assert upstream.requests == []


async def test_connections_over_the_limit_are_turned_away() -> None:
    async with proxied(seam_for(Upstream()), max_connections=1) as endpoint:
        _, held = await open_raw(endpoint)
        await asyncio.sleep(0.05)
        answer = await raw_exchange(endpoint, b"", eof=False)
        held.close()
    assert answer.startswith(b"HTTP/1.1 503 Service Unavailable\r\n")
    assert error_of(answer) == {
        "type": "overloaded_error",
        "message": "bridge/proxy.py: connection: more than 1 connections are open",
    }


async def test_shutdown_cancels_a_request_still_waiting_on_upstream() -> None:
    started = asyncio.Event()

    async def hang(request: httpx2.Request) -> httpx2.Response:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    seam = MediatedHttp("llm", origins=[API], transport=httpx2.MockTransport(hang), kind="model")
    async with running(seam) as ctx:
        async with model_proxy(seam, ctx, api_key=REAL_KEY) as endpoint:
            reader, writer = await open_raw(endpoint)
            writer.write(raw_request(endpoint.token, "content-length: 2", body=b"{}"))
            await writer.drain()
            await asyncio.wait_for(started.wait(), timeout=5)
        assert await asyncio.wait_for(reader.read(), timeout=5) == b""
        writer.close()
        with pytest.raises(OSError):
            await open_raw(endpoint)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"api_key": ""}, "api_key: must be a non-empty string"),
        ({"read_timeout": -1}, "read_timeout: must be a positive finite number"),
        ({"read_timeout": float("nan")}, "read_timeout: must be a positive finite number"),
        ({"max_connections": 0}, "max_connections: must be at least 1"),
        ({"upstream": "api.anthropic.com"}, "upstream: must be an absolute http"),
        ({"upstream": "https://"}, "upstream: must be an absolute http"),
        ({"upstream": "http://[::1"}, "upstream: must be an absolute http"),
        ({"upstream": f"{API}?x=1"}, "upstream: must be scheme://host..port., with no user"),
        ({"upstream": f"{API}#f"}, "upstream: must be scheme://host..port., with no user"),
        (
            {"upstream": "https://user:secret@api.anthropic.com"},
            "upstream: must be scheme://host..port., with no user name, password,",
        ),
        (
            {"upstream": "http://api.anthropic.com"},
            "upstream: .http://api.anthropic.com. is not one of the seam.s origins",
        ),
    ],
)
async def test_the_proxy_settings_are_validated_before_listening(
    options: dict[str, Any], message: str
) -> None:
    seam = seam_for(Upstream())
    async with running(seam) as ctx:
        with pytest.raises(ValueError, match=r"^bridge/proxy.py: " + message.replace("?", r"\?")):
            async with model_proxy(seam, ctx, **{"api_key": REAL_KEY, **options}):
                pass


async def test_an_upstream_with_a_trailing_slash_and_explicit_port_is_normalized() -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream), upstream=f"{API}:443/") as endpoint:
        async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
            await client.get("/v1/models", headers={"x-api-key": endpoint.token})
    assert str(upstream.requests[0].url) == f"{API}/v1/models"


async def test_headers_outside_ascii_cross_the_proxy_with_their_bytes() -> None:
    title = "r\u00e9sum\u00e9 \ud55c\uae00".encode()

    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"{}", headers=[(b"x-title", title)])

    upstream = Upstream(answer)
    async with proxied(seam_for(upstream)) as endpoint:
        request = raw_request(
            endpoint.token, f"content-length: {len(PAYLOAD)}", "connection: close", body=PAYLOAD
        ).replace(b"connection: close", b"x-note: caf\xe9\r\nconnection: close")
        answer_bytes = await raw_exchange(endpoint, request)
    head = answer_bytes.partition(b"\r\n\r\n")[0].split(b"\r\n")
    assert head[0] == b"HTTP/1.1 200 OK"
    assert b"x-title: " + title in head
    [sent] = upstream.requests
    assert (b"x-note", b"caf\xe9") in sent.headers.raw
    assert sent.headers.get_list("x-api-key") == [REAL_KEY]


async def test_an_endpoint_does_not_show_its_token_when_printed() -> None:
    async with proxied(seam_for(Upstream())) as endpoint:
        assert endpoint.token not in repr(endpoint)
        assert endpoint.token not in str(endpoint)
        assert repr(endpoint) == f"ProxyEndpoint(base_url={endpoint.base_url!r})"


@pytest.mark.parametrize("opening", [b"", b"G", b"POST /v1/messages HTTP/1.1\r\nx-api-key: no\r\n"])
async def test_callers_without_the_token_cannot_keep_the_token_holder_out(opening: bytes) -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream), max_connections=2) as endpoint:
        held = [await open_raw(endpoint) for _ in range(2)]
        for _, writer in held:
            writer.write(opening)
            await writer.drain()
        await asyncio.sleep(0.05)
        answer = await raw_exchange(
            endpoint,
            raw_request(endpoint.token, "content-length: 2", "connection: close", body=b"{}"),
            eof=False,
        )
        oldest, newest = held
        assert await asyncio.wait_for(oldest[0].read(), timeout=5) == b""
        newest[1].write(b"x")
        await newest[1].drain()
        for _, writer in held:
            writer.close()
    assert answer.startswith(b"HTTP/1.1 200 OK\r\n")
    assert len(upstream.requests) == 1


async def test_a_full_proxy_keeps_connections_that_have_shown_the_token() -> None:
    upstream = Upstream()
    async with proxied(seam_for(upstream), max_connections=1) as endpoint:
        reader, writer = await open_raw(endpoint)
        writer.write(raw_request(endpoint.token, "content-length: 2", body=b"{}"))
        await writer.drain()
        first = await asyncio.wait_for(reader.readuntil(b'{"ok":true}'), timeout=5)
        answer = await asyncio.wait_for(raw_exchange(endpoint, b"", eof=False), timeout=0.5)
        writer.write(raw_request(endpoint.token, "content-length: 2", body=b"{}"))
        await writer.drain()
        second = await asyncio.wait_for(reader.readuntil(b'{"ok":true}'), timeout=5)
        writer.close()
    assert first.startswith(b"HTTP/1.1 200 OK\r\n")
    assert second.startswith(b"HTTP/1.1 200 OK\r\n")
    assert answer.startswith(b"HTTP/1.1 503 Service Unavailable\r\n")
    assert error_of(answer)["message"] == (
        "bridge/proxy.py: connection: more than 1 connections are open"
    )
    assert len(upstream.requests) == 2


async def test_a_late_caller_with_a_wrong_token_is_turned_away_without_replacing_anyone() -> None:
    async with proxied(seam_for(Upstream()), max_connections=1) as endpoint:
        reader, writer = await open_raw(endpoint)
        await asyncio.sleep(0.05)
        answer = await raw_exchange(endpoint, raw_request("wrong"), eof=False)
        writer.write(raw_request(endpoint.token, "content-length: 2", body=b"{}"))
        await writer.drain()
        kept = await asyncio.wait_for(reader.readuntil(b'{"ok":true}'), timeout=5)
        writer.close()
    assert answer.startswith(b"HTTP/1.1 503 Service Unavailable\r\n")
    assert kept.startswith(b"HTTP/1.1 200 OK\r\n")
