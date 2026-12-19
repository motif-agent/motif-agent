"""A loopback model proxy; each upstream reply is buffered whole, then sent, never streamed."""

import asyncio
import hmac
import json
import math
import secrets
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from http import HTTPStatus

from tystio.agent.bridge.contract import (
    HEADER_ENCODING,
    Owned,
    RequestRefused,
    header_bytes,
    header_text,
)
from tystio.agent.bridge.transport import MediatedHttp, bare_origin
from tystio.agent.kernel.checks import require_count, require_nonempty_text
from tystio.agent.kernel.effects.outcome import MediatedContext
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.sdk.errors import install_hint

MODULE = "bridge/proxy.py"
LOOPBACK = "127.0.0.1"
DEFAULT_UPSTREAM = "https://api.anthropic.com"
DEFAULT_TIMEOUT = 600.0
DEFAULT_READ_TIMEOUT = 30.0
DEFAULT_MAX_CONNECTIONS = 64
DEFAULT_ADMISSION_TIMEOUT = 1.0
TOKEN_HEADER = "x-api-key"
PROXY_TOKEN_BYTES = 32
HTTP_VERSION = "HTTP/1.1"
MAX_HEAD_BYTES = 64 * 1024
MAX_BODY_BYTES = 32 * 1024 * 1024
READ_BYTES = 64 * 1024
HEAD_END = b"\r\n\r\n"
MAX_LEADING_LINE_BREAKS = 8
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-connection",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)
NOT_FORWARDED = HOP_BY_HOP | {TOKEN_HEADER, "authorization", "accept-encoding"}
NOT_RETURNED = HOP_BY_HOP | {"content-encoding"}

INSTALL_HINT = install_hint("claude-agent-sdk")
Headers = list[tuple[str, str]]

try:
    import h11
except ImportError as error:
    raise ImportError(f"{MODULE}: h11: package is not installed; {INSTALL_HINT}") from error


@dataclass(frozen=True)
class ProxyEndpoint:
    base_url: str
    token: str = field(repr=False)

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "base_url", self.base_url)
        require_nonempty_text(MODULE, "token", self.token)

    @property
    def environment(self) -> dict[str, str]:
        return {"ANTHROPIC_BASE_URL": self.base_url, "ANTHROPIC_API_KEY": self.token}


class _Rejected(Exception):
    def __init__(
        self, status: HTTPStatus, kind: str, reason: str, *, subject: str = "request"
    ) -> None:
        super().__init__(f"{MODULE}: {subject}: {reason}")
        self.status = status
        self.kind = kind


def _bad(reason: str) -> _Rejected:
    return _Rejected(HTTPStatus.BAD_REQUEST, "invalid_request_error", reason)


@dataclass(frozen=True)
class _Request:
    method: str
    target: str
    headers: Headers
    body: bytes
    keep_alive: bool


def _values(headers: Headers, name: str) -> list[str]:
    return [value for key, value in headers if key == name]


def _tokens(headers: Headers, name: str) -> list[str]:
    return [
        part.strip().lower()
        for value in _values(headers, name)
        for part in value.split(",")
        if part.strip()
    ]


@dataclass
class _Wire:
    """The connection's reader, with the bytes a parser read past the end of the last request."""

    reader: asyncio.StreamReader
    left: bytes = b""

    async def read(self) -> bytes:
        if self.left:
            data, self.left = self.left, b""
            return data
        return await self.reader.read(READ_BYTES)


async def _opening(wire: _Wire) -> bytes:
    """The first bytes of a request, after the line breaks a client may send between requests."""
    skipped = 0
    while data := await wire.read():
        stripped = data.lstrip(b"\r\n")
        skipped += len(data) - len(stripped)
        if skipped > MAX_LEADING_LINE_BREAKS:
            raise _bad("too many line breaks before the request line")
        if stripped:
            return stripped
    return b""


def _head_too_large() -> _Rejected:
    return _Rejected(
        HTTPStatus.REQUEST_HEADER_FIELDS_TOO_LARGE,
        "invalid_request_error",
        f"request head is larger than {MAX_HEAD_BYTES} bytes",
    )


def _too_large() -> _Rejected:
    return _Rejected(
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        "request_too_large",
        f"request body is larger than {MAX_BODY_BYTES} bytes",
    )


def _next_event(parser: h11.Connection, part: str) -> object:
    try:
        return parser.next_event()
    except h11.RemoteProtocolError as error:
        if error.error_status_hint == HTTPStatus.REQUEST_HEADER_FIELDS_TOO_LARGE:
            raise _head_too_large() from error
        raise _Rejected(
            HTTPStatus(error.error_status_hint),
            "invalid_request_error",
            f"request {part} is not valid HTTP/1.1",
        ) from error


async def _read_head(wire: _Wire, parser: h11.Connection, data: bytes) -> h11.Request:
    received = bytearray()
    while True:
        received += data
        parser.receive_data(data)
        event = _next_event(parser, "head")
        if isinstance(event, h11.Request):
            break
        if not (data := await wire.read()):
            raise _bad("connection closed inside the request head")
    head = received[: received.index(HEAD_END)]
    if len(head) + len(HEAD_END) > MAX_HEAD_BYTES:
        raise _head_too_large()
    # Why: h11 joins a folded line to the header above it; a proxy refuses it instead.
    if b"\n " in head or b"\n\t" in head:
        raise _bad("folded header lines are not accepted")
    return event


def _checked(request: h11.Request, headers: Headers) -> None:
    if request.http_version != b"1.1":
        raise _Rejected(
            HTTPStatus.HTTP_VERSION_NOT_SUPPORTED, "invalid_request_error", "only HTTP/1.1"
        )
    if not request.target.startswith(b"/"):
        raise _bad("only origin-form targets such as /v1/messages are served")
    # Why: h11 frames such a request by Transfer-Encoding; a proxy refuses it against smuggling.
    if _values(headers, "transfer-encoding") and _values(headers, "content-length"):
        raise _bad("Transfer-Encoding and Content-Length must not be sent together")
    if _tokens(headers, "content-encoding") not in ([], ["identity"]):
        raise _Rejected(
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            "invalid_request_error",
            "compressed request bodies are not supported",
        )
    if _values(headers, "expect"):
        raise _Rejected(
            HTTPStatus.EXPECTATION_FAILED, "invalid_request_error", "Expect is not supported"
        )
    if any(int(length) > MAX_BODY_BYTES for length in _values(headers, "content-length")):
        raise _too_large()


async def _read_body(wire: _Wire, parser: h11.Connection) -> bytes:
    body = bytearray()
    while not isinstance(event := _next_event(parser, "body"), h11.EndOfMessage):
        if isinstance(event, h11.Data):
            body += event.data
            if len(body) > MAX_BODY_BYTES:
                raise _too_large()
        elif data := await wire.read():
            parser.receive_data(data)
        else:
            raise _bad("request body ended early or is malformed")
    wire.left = parser.trailing_data[0]
    return bytes(body)


def _forwarded(headers: Headers, api_key: str) -> Headers:
    dropped = NOT_FORWARDED | set(_tokens(headers, "connection"))
    kept = [(name, value) for name, value in headers if name not in dropped]
    return [*kept, (TOKEN_HEADER, api_key), ("accept-encoding", "identity")]


def _returned(headers: Iterable[tuple[str, str]]) -> Headers:
    return [(name, value) for name, value in headers if name.lower() not in NOT_RETURNED]


def _error_answer(status: HTTPStatus, kind: str, message: str) -> tuple[int, Headers, bytes]:
    body = {"type": "error", "error": {"type": kind, "message": message}}
    return status, [("content-type", "application/json")], json.dumps(body).encode("utf-8")


def _encoded(
    status: int, headers: Headers, body: bytes, *, keep_alive: bool, head_only: bool = False
) -> bytes:
    try:
        phrase = HTTPStatus(status).phrase
    except ValueError:
        phrase = ""
    lines = [f"{HTTP_VERSION} {status} {phrase}".rstrip()]
    lines += [f"{name}: {value}" for name, value in headers]
    lines += [
        f"content-length: {len(body)}",
        f"connection: {'keep-alive' if keep_alive else 'close'}",
    ]
    head = ("\r\n".join(lines) + "\r\n\r\n").encode(HEADER_ENCODING)
    return head if head_only else head + body


class _ModelProxy:
    def __init__(
        self,
        seam: MediatedHttp,
        ctx: MediatedContext,
        *,
        api_key: str,
        upstream: str,
        timeout: float,
        read_timeout: float,
        max_connections: int,
    ) -> None:
        self._read_timeout = read_timeout
        self._max_connections = max_connections
        self._client = seam.client(ctx, timeout=timeout)
        self._ownership = Owned(self._client, owned=True)
        self._api_key = api_key
        self._upstream = upstream
        self.token = secrets.token_urlsafe(PROXY_TOKEN_BYTES)
        self._connections: set[asyncio.Task[None]] = set()
        self._late: set[asyncio.Task[None]] = set()
        self._unproven: dict[asyncio.Task[None], None] = {}

    def _authenticate(self, headers: Headers) -> None:
        presented = _values(headers, TOKEN_HEADER)
        if len(presented) != 1 or not hmac.compare_digest(
            presented[0].encode("utf-8"), self.token.encode("utf-8")
        ):
            raise _Rejected(
                HTTPStatus.UNAUTHORIZED,
                "authentication_error",
                f"{TOKEN_HEADER} must carry this proxy's token",
            )

    def _timed_out(self, what: str) -> _Rejected:
        return _Rejected(
            HTTPStatus.REQUEST_TIMEOUT,
            "invalid_request_error",
            f"{what} was not received within {self._read_timeout} seconds",
        )

    def _full(self) -> _Rejected:
        return _Rejected(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "overloaded_error",
            f"more than {self._max_connections} connections are open",
            subject="connection",
        )

    async def _read_late(self, wire: _Wire, connection: asyncio.Task[None]) -> _Request:
        """Over the limit, a request with the token replaces a caller that has shown none."""
        if (
            len(self._late) >= self._max_connections
            or not self._unproven.keys() & self._connections
        ):
            raise self._full()
        self._late.add(connection)
        try:
            request = await self._read(
                wire, patience=min(self._read_timeout, DEFAULT_ADMISSION_TIMEOUT)
            )
        except _Rejected:
            if connection in self._unproven:
                raise self._full() from None
            raise
        finally:
            self._late.discard(connection)
        if request is None:
            raise self._full()
        if len(self._connections) >= self._max_connections:
            replaced = next((held for held in self._unproven if held in self._connections), None)
            if replaced is None:
                raise self._full()
            self._connections.discard(replaced)
            replaced.cancel()
        return request

    async def _read(self, wire: _Wire, *, patience: float | None = None) -> _Request | None:
        patience = self._read_timeout if patience is None else patience
        try:
            async with asyncio.timeout(patience):
                first = await _opening(wire)
        except TimeoutError:
            return None
        if not first:
            return None
        parser = h11.Connection(h11.SERVER, max_incomplete_event_size=MAX_HEAD_BYTES)
        try:
            async with asyncio.timeout(patience):
                request = await _read_head(wire, parser, first)
                headers = header_text(request.headers.raw_items())
                self._authenticate(headers)
                task = asyncio.current_task()
                if task is not None:
                    self._unproven.pop(task, None)
        except TimeoutError as error:
            raise self._timed_out("request head") from error
        _checked(request, headers)
        try:
            async with asyncio.timeout(self._read_timeout):
                body = await _read_body(wire, parser)
        except TimeoutError as error:
            raise self._timed_out("request body") from error
        keep_alive = "close" not in _tokens(headers, "connection")
        method = request.method.decode(HEADER_ENCODING)
        return _Request(method, request.target.decode(HEADER_ENCODING), headers, body, keep_alive)

    async def _answer(self, request: _Request) -> tuple[int, Headers, bytes]:
        try:
            response = await self._client.request(
                request.method,
                self._upstream + request.target,
                headers=header_bytes(_forwarded(request.headers, self._api_key)),
                content=request.body,
            )
        except (RequestRefused, MediationDenied) as error:
            refusal = error.reason if isinstance(error, MediationDenied) else error
            return _error_answer(
                HTTPStatus.FORBIDDEN,
                "permission_error",
                f"{MODULE}: request: refused by mediation: {refusal}",
            )
        except Exception as error:  # noqa: BLE001 -- an upstream failure becomes a 502 answer to the SDK
            return _error_answer(
                HTTPStatus.BAD_GATEWAY,
                "api_error",
                f"{MODULE}: request: upstream call failed ({type(error).__name__})",
            )
        return response.status_code, _returned(header_text(response.headers.raw)), response.content

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connection = asyncio.current_task()
        if connection is None:
            writer.close()
            return
        self._unproven[connection] = None
        wire = _Wire(reader)
        late = len(self._connections) >= self._max_connections
        if not late:
            self._connections.add(connection)
        try:
            while True:
                try:
                    if late:
                        request: _Request | None = await self._read_late(wire, connection)
                        self._connections.add(connection)
                        late = False
                    else:
                        request = await self._read(wire)
                except _Rejected as rejected:
                    status, headers, body = _error_answer(
                        rejected.status, rejected.kind, str(rejected)
                    )
                    writer.write(_encoded(status, headers, body, keep_alive=False))
                    await writer.drain()
                    return
                if request is None:
                    return
                status, headers, body = await self._answer(request)
                writer.write(
                    _encoded(
                        status,
                        headers,
                        body,
                        keep_alive=request.keep_alive,
                        head_only=request.method == "HEAD",
                    )
                )
                await writer.drain()
                if not request.keep_alive:
                    return
        except ConnectionError:
            return
        finally:
            writer.close()
            with suppress(ConnectionError):
                await writer.wait_closed()
            self._connections.discard(connection)
            self._unproven.pop(connection, None)

    async def aclose(self) -> None:
        waiting = [*self._connections, *self._late]
        for connection in waiting:
            connection.cancel()
        await asyncio.gather(*waiting, return_exceptions=True)
        await self._ownership.aclose()


def _checked_upstream(upstream: str) -> str:
    parsed = bare_origin(MODULE, "upstream", upstream)
    return f"{parsed.scheme}://{parsed.netloc.decode('ascii')}"


@asynccontextmanager
async def model_proxy(
    seam: MediatedHttp,
    ctx: MediatedContext,
    *,
    api_key: str,
    upstream: str = DEFAULT_UPSTREAM,
    timeout: float = DEFAULT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
    max_connections: int = DEFAULT_MAX_CONNECTIONS,
) -> AsyncIterator[ProxyEndpoint]:
    require_nonempty_text(MODULE, "api_key", api_key)
    if not math.isfinite(read_timeout) or read_timeout <= 0:
        raise ValueError(f"{MODULE}: read_timeout: must be a positive finite number")
    require_count(MODULE, "max_connections", max_connections, at_least=1)
    upstream = _checked_upstream(upstream)
    if not seam.allows(upstream):
        raise ValueError(f"{MODULE}: upstream: '{upstream}' is not one of the seam's origins")
    proxy = _ModelProxy(
        seam,
        ctx,
        api_key=api_key,
        upstream=upstream,
        timeout=timeout,
        read_timeout=read_timeout,
        max_connections=max_connections,
    )
    try:
        server = await asyncio.start_server(proxy.serve, LOOPBACK, 0, limit=READ_BYTES)
    except BaseException:
        await proxy.aclose()
        raise
    try:
        port = server.sockets[0].getsockname()[1]
        yield ProxyEndpoint(f"http://{LOOPBACK}:{port}", proxy.token)
    finally:
        server.close()
        await proxy.aclose()
        await server.wait_closed()


__all__ = ["ProxyEndpoint", "model_proxy"]
