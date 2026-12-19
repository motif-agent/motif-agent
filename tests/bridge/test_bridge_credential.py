import gzip
from collections.abc import AsyncIterator, Callable
from urllib.parse import parse_qs, quote

import httpx2
import pytest

import tystio.agent.bridge.transport as bridge
from tystio.agent.bridge.transport import CredentialTransport, ResponseTooLarge, UpstreamError

KEY = "test-key-0123456789"
URL = "https://api.example.test/v1/items?page=2"
Handler = Callable[[httpx2.Request], httpx2.Response]


def recording(sent: list[httpx2.Request], handler: Handler | None = None) -> httpx2.MockTransport:
    def upstream(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={}) if handler is None else handler(request)

    return httpx2.MockTransport(upstream)


def test_the_key_comes_from_the_argument_before_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EXAMPLE_KEY", " from-environment ")
    assert CredentialTransport(variable="EXAMPLE_KEY", query="k")._key == "from-environment"
    chosen = CredentialTransport(key=f" {KEY} ", variable="EXAMPLE_KEY", query="k")
    assert chosen._key == KEY
    assert repr(chosen) == "CredentialTransport(key=<hidden>)"
    assert KEY not in repr(chosen)


@pytest.mark.parametrize(
    ("key", "variable", "message"),
    [
        (None, "EXAMPLE_KEY", "give the key as key= or in the EXAMPLE_KEY environment variable"),
        ("  ", None, "^bridge/transport.py: key: give the key as key=$"),
        (None, None, "give the key as key=$"),
    ],
)
def test_a_missing_or_blank_key_names_where_to_give_it(
    monkeypatch: pytest.MonkeyPatch, key: str | None, variable: str | None, message: str
) -> None:
    monkeypatch.delenv("EXAMPLE_KEY", raising=False)
    with pytest.raises(ValueError, match=message):
        CredentialTransport(key=key, variable=variable, query="k")


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({}, "query: give exactly one of query= or header="),
        ({"query": "k", "header": "X-Key"}, "query: give exactly one of query= or header="),
        ({"query": " "}, "query: must be a non-empty string"),
        ({"header": ""}, "header: must be a non-empty string"),
        ({"query": "k", "prefix": "Bearer"}, "prefix: give a non-empty prefix only together"),
        ({"header": "Authorization", "prefix": " "}, "prefix: give a non-empty prefix only"),
        ({"query": "k", "max_bytes": 0}, "max_bytes: must be a positive whole number"),
        ({"query": "k", "max_bytes": True}, "max_bytes: must be a positive whole number"),
        ({"query": "k", "max_bytes": "10"}, "max_bytes: must be a positive whole number"),
    ],
)
def test_the_placement_and_the_limit_are_checked_when_made(
    options: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        CredentialTransport(key=KEY, **options)  # type: ignore[arg-type]


async def test_the_key_is_added_as_a_query_parameter_only_on_the_upstream_leg() -> None:
    sent: list[httpx2.Request] = []
    keyed = CredentialTransport(key=KEY, query="api_key", upstream=recording(sent))
    request = httpx2.Request("GET", URL, headers={"accept": "application/json"})
    reply = await keyed.handle_async_request(request)
    assert parse_qs(sent[0].url.query.decode()) == {"page": ["2"], "api_key": [KEY]}
    assert sent[0].headers["accept"] == "application/json"
    assert "api_key" not in str(request.url)
    assert reply.request is request
    assert reply.json() == {}


@pytest.mark.parametrize(
    ("prefix", "value"), [(None, KEY), ("Bearer", f"Bearer {KEY}"), (" Token ", f"Token {KEY}")]
)
async def test_the_key_is_added_as_a_header_with_an_optional_prefix(
    prefix: str | None, value: str
) -> None:
    sent: list[httpx2.Request] = []
    keyed = CredentialTransport(
        key=KEY, header="Authorization", prefix=prefix, upstream=recording(sent)
    )
    request = httpx2.Request("POST", URL, content=b'{"a": 1}')
    await keyed.handle_async_request(request)
    assert sent[0].headers["authorization"] == value
    assert sent[0].url == request.url
    assert sent[0].content == b'{"a": 1}'
    assert "authorization" not in request.headers


class Upstream(httpx2.AsyncBaseTransport):
    def __init__(self) -> None:
        self.closed = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={}, request=request)

    async def aclose(self) -> None:
        self.closed += 1


async def test_the_default_upstream_is_owned_and_closed_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[Upstream] = []

    def environment() -> Upstream:
        made.append(Upstream())
        return made[-1]

    monkeypatch.setattr(bridge, "EnvironmentTransport", environment)
    keyed = CredentialTransport(key=KEY, query="k")
    await keyed.handle_async_request(httpx2.Request("GET", URL))
    await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert len(made) == 1
    await keyed.aclose()
    await keyed.aclose()
    assert made[0].closed == 1


async def test_an_injected_upstream_is_borrowed_and_never_closed() -> None:
    upstream = Upstream()
    keyed = CredentialTransport(key=KEY, query="k", upstream=upstream)
    await keyed.handle_async_request(httpx2.Request("GET", URL))
    await keyed.aclose()
    await keyed.aclose()
    assert upstream.closed == 0


def sized(content: bytes, **headers: str) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=content, headers=headers)

    return handler


def streamed(size: int, count: int) -> Handler:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(count):
            yield b" " * size

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=chunks())

    return handler


@pytest.mark.parametrize(
    "handler",
    [
        sized(b" " * 101),
        sized(b"{}", **{"content-length": "101"}),
        sized(b"{}", **{"content-length": "1000"}),
        sized(b"{}", **{"content-length": "9" * 5000}),
        streamed(30, 4),
    ],
)
async def test_a_body_over_the_limit_is_refused_by_header_or_while_streaming(
    handler: Handler,
) -> None:
    keyed = CredentialTransport(key=KEY, query="k", max_bytes=100, upstream=recording([], handler))
    with pytest.raises(ResponseTooLarge, match="^bridge/contract.py: response: larger than 100 "):
        await keyed.handle_async_request(httpx2.Request("GET", URL))


@pytest.mark.parametrize(
    "handler",
    [sized(b" " * 100), sized(b"{}", **{"content-length": "0002"}), streamed(25, 4)],
)
async def test_a_body_at_the_limit_is_passed_on(handler: Handler) -> None:
    keyed = CredentialTransport(key=KEY, query="k", max_bytes=100, upstream=recording([], handler))
    reply = await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert len(reply.content) <= 100


async def test_the_limit_error_is_raised_again_without_context() -> None:
    keyed = CredentialTransport(
        key=KEY, query="k", max_bytes=10, upstream=recording([], streamed(11, 1))
    )
    with pytest.raises(ResponseTooLarge) as caught:
        await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert caught.value.limit == 10
    assert (caught.value.__cause__, caught.value.__context__) == (None, None)


async def test_a_compressed_body_is_passed_on_decoded_without_its_body_headers() -> None:
    body = gzip.compress(b'{"ok": true}')
    handler = sized(body, **{"content-encoding": "gzip", "x-trace": "1"})
    keyed = CredentialTransport(key=KEY, query="k", upstream=recording([], handler))
    reply = await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert reply.json() == {"ok": True}
    assert "content-encoding" not in reply.headers
    assert reply.headers["content-length"] == str(len(b'{"ok": true}'))
    assert reply.headers["x-trace"] == "1"


def failing(error: Exception) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return httpx2.MockTransport(handler)


SPECIAL = "key with/slash&more"


@pytest.mark.parametrize(
    ("raised", "kind", "message"),
    [
        (httpx2.ConnectError(f"refused {KEY} and {KEY}"), httpx2.ConnectError, "refused <hidden>"),
        (httpx2.ReadTimeout(f"k={KEY}"), httpx2.ReadTimeout, "k=<hidden>"),
        (ValueError(f"bad {KEY}"), ValueError, "bad <hidden>"),
        (KeyError(KEY), UpstreamError, "^bridge/transport.py: upstream: KeyError: '<hidden>'$"),
    ],
)
async def test_upstream_errors_are_raised_again_without_the_key(
    raised: Exception, kind: type[Exception], message: str
) -> None:
    keyed = CredentialTransport(key=KEY, query="k", upstream=failing(raised))
    with pytest.raises(kind, match=message) as caught:
        await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert caught.value is not raised
    assert KEY not in str(caught.value)
    assert (caught.value.__cause__, caught.value.__context__) == (None, None)
    if isinstance(caught.value, httpx2.RequestError):
        with pytest.raises(RuntimeError):
            caught.value.request  # noqa: B018
    if isinstance(caught.value, UpstreamError):
        assert (caught.value.kind, caught.value.detail) == ("KeyError", "'<hidden>'")


async def test_a_url_quoted_key_is_hidden_too() -> None:
    quoted = quote(SPECIAL, safe="")
    keyed = CredentialTransport(
        key=SPECIAL, header="X-Api-Key", upstream=failing(RuntimeError(f"{quoted} / {SPECIAL}"))
    )
    with pytest.raises(UpstreamError) as caught:
        await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert caught.value.detail == "<hidden> / <hidden>"


async def test_a_form_encoded_key_is_hidden_too() -> None:
    plus = CredentialTransport(
        key="a b", query="k", upstream=failing(httpx2.ConnectError("failed /p?k=a+b"))
    )
    with pytest.raises(httpx2.ConnectError) as caught:
        await plus.handle_async_request(httpx2.Request("GET", URL))
    assert str(caught.value) == "failed /p?k=<hidden>"


async def test_a_reply_header_that_echoes_the_key_is_hidden() -> None:
    def redirect(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(301, headers={"location": str(request.url), "x-note": KEY})

    keyed = CredentialTransport(key=KEY, query="k", upstream=recording([], redirect))
    reply = await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert reply.headers["location"] == "https://api.example.test/v1/items?page=2&k=<hidden>"
    assert reply.headers["x-note"] == "<hidden>"


@pytest.mark.parametrize("value", ["caf\u00e9".encode(), b"caf\xe9"])
async def test_a_reply_header_outside_ascii_is_passed_on_with_its_bytes(value: bytes) -> None:
    def titled(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, content=b"{}", headers=[(b"X-Title", value), (b"x-k", KEY.encode())]
        )

    keyed = CredentialTransport(key=KEY, query="k", upstream=recording([], titled))
    reply = await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert (b"x-title", value) in reply.headers.raw
    assert reply.headers["x-k"] == "<hidden>"


@pytest.mark.parametrize("key", [KEY, SPECIAL, "a b"])
async def test_a_reply_body_that_echoes_the_key_is_hidden(key: str) -> None:
    def echo(request: httpx2.Request) -> httpx2.Response:
        text = f"bad request: {request.url} raw={key} quoted={quote(key, safe='')}"
        return httpx2.Response(400, content=text.encode())

    keyed = CredentialTransport(key=key, query="k", upstream=recording([], echo))
    reply = await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert reply.content == (
        b"bad request: https://api.example.test/v1/items?page=2&k=<hidden>"
        b" raw=<hidden> quoted=<hidden>"
    )
    assert int(reply.headers["content-length"]) == len(reply.content)


async def test_a_compressed_reply_body_that_echoes_the_key_is_hidden() -> None:
    def echo(request: httpx2.Request) -> httpx2.Response:
        packed = gzip.compress(f"sent {KEY}".encode())
        return httpx2.Response(200, headers={"content-encoding": "gzip"}, content=packed)

    keyed = CredentialTransport(key=KEY, header="X-Api-Key", upstream=recording([], echo))
    reply = await keyed.handle_async_request(httpx2.Request("GET", URL))
    assert reply.content == b"sent <hidden>"
