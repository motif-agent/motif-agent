import asyncio
import ipaddress
import os
import secrets
import threading
import urllib.parse
import urllib.request
import weakref
from collections.abc import AsyncGenerator, Iterable, Mapping
from types import MappingProxyType
from typing import Any, Literal

from motif.agent.bridge.contract import (
    HTTP_ACTION,
    TOKEN_FIELD,
    Inspect,
    Owned,
    RequestRefused,
    encoded_reply,
    header_bytes,
    header_text,
    held_token,
    holding,
    reply_body,
    without_token,
)
from motif.agent.core.digest import strict_json
from motif.agent.core.effects.outcome import MediatedContext
from motif.agent.core.mediation.kernel import Adapter, Operation, OperationKind, Route

MODULE = "bridge/transport.py"
REQUEST_TOKEN_BYTES = 16
DECODED_BODY_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})
DEFAULT_PORTS = MappingProxyType({"http": 80, "https": 443})
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
DEFAULT_MEDIATED_BYTES = 32 * 1024 * 1024
WIRE_EXTENSIONS = frozenset({"timeout"})
HOST_HEADER = b"host"
METHOD_OVERRIDES = frozenset({"x-http-method-override", "x-http-method", "x-method-override"})
HIDDEN = "<hidden>"
type HttpKind = Literal["model", "service"]
HTTP_KINDS: Mapping[str, OperationKind] = MappingProxyType(
    {"model": OperationKind.MODEL_CALL, "service": OperationKind.SERVICE_CALL}
)
INSTALL_HINT = "install a model SDK extra such as: pip install 'motif-agent[anthropic]'"
CLIENT_OPTIONS = frozenset(
    {
        "auth",
        "base_url",
        "cookies",
        "follow_redirects",
        "headers",
        "max_redirects",
        "params",
        "timeout",
    }
)

try:
    import httpx2
except ImportError as error:
    raise ImportError(f"{MODULE}: httpx2: package is not installed; {INSTALL_HINT}") from error


def origin_of(url: "httpx2.URL | str") -> str:
    parsed = url if isinstance(url, httpx2.URL) else httpx2.URL(url)
    scheme = parsed.scheme.lower()
    if scheme not in DEFAULT_PORTS or not parsed.host:
        raise ValueError(f"{MODULE}: origin: '{parsed}' is not an absolute http(s) URL")
    port = parsed.port or DEFAULT_PORTS[scheme]
    return f"{scheme}://{parsed.host.lower()}:{port}"


def _origin_text(url: httpx2.URL) -> str:
    try:
        return origin_of(url)
    except ValueError:
        return f"{url.scheme}://{url.netloc.decode('ascii', 'replace')}"


def bare_origin(module: str, name: str, value: str) -> httpx2.URL:
    """An http(s) ``scheme://host[:port]``; errors never repeat a value that may hold a password."""
    try:
        parsed = httpx2.URL(value)
    except httpx2.InvalidURL:
        raise ValueError(f"{module}: {name}: must be an absolute http(s) URL") from None
    if parsed.scheme.lower() not in DEFAULT_PORTS or not parsed.host:
        raise ValueError(f"{module}: {name}: must be an absolute http(s) URL")
    if parsed.userinfo or parsed.raw_path not in {b"", b"/"} or parsed.fragment:
        raise ValueError(
            f"{module}: {name}: must be scheme://host[:port], with no user name, password, path, "
            "query or fragment"
        )
    return parsed


def _checked_origins(origins: Iterable[str]) -> frozenset[str]:
    if isinstance(origins, str):
        raise ValueError(f"{MODULE}: origins: pass a collection of origins, not one string")
    checked: set[str] = set()
    for origin in origins:
        checked.add(origin_of(bare_origin(MODULE, "origins", origin)))
    if not checked:
        raise ValueError(f"{MODULE}: origins: name at least one upstream origin")
    return frozenset(checked)


def _body_of(request: httpx2.Request) -> Any:
    if not request.content:
        return None
    try:
        return strict_json(request.content)
    except ValueError as error:
        raise RequestRefused(
            f"{MODULE}: body: only JSON request bodies with unique keys are mediated"
        ) from error


def wire_extensions(extensions: Mapping[str, Any]) -> dict[str, Any]:
    """Only extensions that leave the request line, authority and TLS name as inspected."""
    return {name: value for name, value in extensions.items() if name in WIRE_EXTENSIONS}


def _wire_request(request: httpx2.Request) -> httpx2.Request:
    """The request as inspected: Host from the URL, no target, SNI or method override."""
    overrides = sorted(name for name in METHOD_OVERRIDES if name in request.headers)
    if overrides:
        raise RequestRefused(
            f"{MODULE}: headers: {overrides} would change the method after it is inspected"
        )
    headers = [(name, value) for name, value in request.headers.raw if name.lower() != HOST_HEADER]
    return httpx2.Request(
        request.method,
        request.url,
        headers=headers,
        content=request.content,
        extensions=wire_extensions(request.extensions),
    )


async def _bounded_body(reply: httpx2.Response, limit: int) -> bytes:
    declared = reply.headers.get("content-length", "").strip().lstrip("0")
    digits = declared.isascii() and declared.isdigit()
    if digits and (len(declared) > len(str(limit)) or int(declared) > limit):
        raise ResponseTooLarge(limit)
    body = bytearray()
    async for chunk in reply.aiter_bytes():
        body += chunk
        if len(body) > limit:
            raise ResponseTooLarge(limit)
    return bytes(body)


def _require_limit(max_bytes: int) -> int:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
        raise ValueError(f"{MODULE}: max_bytes: must be a positive whole number of bytes")
    return max_bytes


def _described(token: str, request: httpx2.Request) -> dict[str, Any]:
    return {
        "token": token,
        "origin": _origin_text(request.url),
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
        origins: Iterable[str],
        kind: HttpKind,
        transport: httpx2.AsyncBaseTransport | None = None,
        inspect: Inspect | None = None,
        max_bytes: int = DEFAULT_MEDIATED_BYTES,
    ) -> None:
        """``kind`` is ``"model"`` or ``"service"``; a reply body over ``max_bytes`` is refused."""
        if not resource:
            raise ValueError(f"{MODULE}: resource: must be non-empty")
        if kind not in HTTP_KINDS:
            raise ValueError(
                f"{MODULE}: kind: {kind!r} must be 'model' for a model API "
                "or 'service' for any other HTTP service"
            )
        self.resource = resource
        self.kind: HttpKind = kind
        self.origins = _checked_origins(origins)
        self._upstream = transport or EnvironmentTransport()
        self._ownership = Owned(self._upstream, owned=transport is None)
        self._inspect = inspect
        self._max_bytes = _require_limit(max_bytes)
        self._pending: dict[str, httpx2.Request] = {}

    @property
    def route(self) -> Route:
        return (HTTP_KINDS[self.kind], self.resource, HTTP_ACTION)

    @property
    def adapter(self) -> Adapter:
        return self._send

    def client(self, ctx: MediatedContext, **options: Any) -> httpx2.AsyncClient:
        """A client whose every request is mediated; only ``CLIENT_OPTIONS`` may be given."""
        refused = sorted(set(options) - CLIENT_OPTIONS)
        if refused:
            raise ValueError(
                f"{MODULE}: client: {', '.join(refused)} cannot be set on a mediated client, "
                "whose transport and proxy stay fixed so that no request bypasses mediation; "
                f"use only {sorted(CLIENT_OPTIONS)}"
            )
        return httpx2.AsyncClient(**options, transport=_SeamTransport(self, ctx), trust_env=False)

    async def aclose(self) -> None:
        await self._ownership.aclose()

    def allows(self, url: "httpx2.URL | str") -> bool:
        try:
            return origin_of(url) in self.origins
        except ValueError:
            return False

    def _require_allowed(self, request: httpx2.Request) -> None:
        if not self.allows(request.url):
            raise RequestRefused(
                f"{MODULE}: origin: {request.url.scheme}://{request.url.netloc.decode('ascii')} "
                "is not an allowed upstream"
            )

    async def _mediate(self, ctx: MediatedContext, request: httpx2.Request) -> httpx2.Response:
        token = secrets.token_hex(REQUEST_TOKEN_BYTES)
        wire = _wire_request(request)
        described = _described(token, wire)
        self._pending[token] = wire
        try:
            with holding(token):
                reply = await ctx.invoke(*self.route, without_token(described))
        finally:
            self._pending.pop(token, None)
        return httpx2.Response(
            reply["status"],
            headers=header_bytes(reply["headers"]),
            content=reply_body(reply),
            request=request,
        )

    async def _send(self, content: bytes, operation: Operation) -> bytes:
        described = strict_json(content)
        token = held_token(described)
        request = None if token is None else self._pending.get(token)
        if request is None:
            raise RequestRefused(f"{MODULE}: request: no pending request for this operation")
        self._require_allowed(request)
        if self._inspect is not None:
            self._inspect({**described, TOKEN_FIELD: token})
        response = await self._upstream.handle_async_request(request)
        try:
            body = await _bounded_body(response, self._max_bytes)
        finally:
            await response.aclose()
        headers = [
            (name, value)
            for name, value in header_text(response.headers.raw)
            if name not in DECODED_BODY_HEADERS
        ]
        return encoded_reply(response.status_code, headers, body)


def _bypasses_proxy(url: httpx2.URL, no_proxy: str) -> bool:
    """``urllib.request.proxy_bypass``, plus ``*.domain``, CIDR and IP entries it does not read."""
    names = {url.host.lower(), url.raw_host.decode("ascii", "replace").lower()}
    if any(urllib.request.proxy_bypass(name) for name in names):
        return True
    address = _ip_address(url.host)
    for entry in (part.strip().lower() for part in no_proxy.split(",")):
        if entry.startswith("*."):
            if any(name.endswith(entry[1:]) or name == entry[2:] for name in names):
                return True
        elif address is not None and _matches_address(address, entry):
            return True
    return False


def _matches_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address, entry: str) -> bool:
    try:
        if "/" in entry:
            return address in ipaddress.ip_network(entry, strict=False)
        return address == ipaddress.ip_address(entry.strip("[]"))
    except ValueError:
        return False


def _ip_address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


class _LoopTransports:
    def __init__(self) -> None:
        self.direct = httpx2.AsyncHTTPTransport()
        self.proxied: dict[str, httpx2.AsyncHTTPTransport] = {}
        self._held: AsyncGenerator[None] | None = None
        self._closed = False

    def choose(self, url: httpx2.URL) -> httpx2.AsyncBaseTransport:
        proxies = urllib.request.getproxies()
        if _bypasses_proxy(url, proxies.get("no", "")):
            return self.direct
        proxy = proxies.get(url.scheme) or proxies.get("all")
        if not proxy:
            return self.direct
        if "://" not in proxy:
            proxy = f"http://{proxy}"
        found = self.proxied.get(proxy)
        if found is None:
            found = self.proxied[proxy] = httpx2.AsyncHTTPTransport(proxy=proxy)
        return found

    async def hold(self) -> None:
        """Close at loop shutdown: ``asyncio.run`` closes the loop's live async generators."""
        self._held = self._until_shutdown()
        await anext(self._held)

    async def _until_shutdown(self) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            self._held = None
            await self._close_transports()

    async def aclose(self) -> None:
        held = self._held
        if held is None:
            await self._close_transports()
        else:
            await held.aclose()

    async def _close_transports(self) -> None:
        if self._closed:
            return
        self._closed = True
        for transport in (self.direct, *self.proxied.values()):
            await transport.aclose()


class EnvironmentTransport(httpx2.AsyncBaseTransport):
    """One transport pair per event loop, closed by ``aclose`` or when that loop shuts down."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pairs: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopTransports] = (
            weakref.WeakKeyDictionary()
        )

    def _drop_closed_loops(self) -> None:
        for stale in [found for found in self._pairs if found.is_closed()]:
            del self._pairs[stale]

    def _claim(self, loop: asyncio.AbstractEventLoop) -> tuple[_LoopTransports, bool]:
        with self._lock:
            self._drop_closed_loops()
            pair = self._pairs.get(loop)
            if pair is not None:
                return pair, False
            pair = self._pairs[loop] = _LoopTransports()
            return pair, True

    async def _pair(self) -> _LoopTransports:
        pair, created = self._claim(asyncio.get_running_loop())
        if created:
            await pair.hold()
        return pair

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        pair = await self._pair()
        return await pair.choose(request.url).handle_async_request(request)

    async def aclose(self) -> None:
        """Closes this loop's pair; a pair of another live loop is closed when that loop ends."""
        with self._lock:
            self._drop_closed_loops()
            pair = self._pairs.pop(asyncio.get_running_loop(), None)
        if pair is not None:
            await pair.aclose()


class ResponseTooLarge(RuntimeError):
    def __init__(self, limit: int) -> None:
        super().__init__(f"{MODULE}: response: larger than {limit} bytes")
        self.limit = limit


class UpstreamError(RuntimeError):
    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{MODULE}: upstream: {kind}: {detail}")
        self.kind = kind
        self.detail = detail


def _credential(key: str | None, variable: str | None) -> str:
    if key is None and variable is not None:
        key = os.environ.get(variable, "")
    if not isinstance(key, str) or not key.strip():
        source = "" if variable is None else f" or in the {variable} environment variable"
        raise ValueError(f"{MODULE}: key: give the key as key={source}")
    return key.strip()


def _placement(query: str | None, header: str | None, prefix: str | None) -> None:
    if (query is None) == (header is None):
        raise ValueError(f"{MODULE}: query: give exactly one of query= or header=")
    for argument, name in (("query", query), ("header", header)):
        if name is not None and not name.strip():
            raise ValueError(f"{MODULE}: {argument}: must be a non-empty name")
    if prefix is not None and (header is None or not prefix.strip()):
        raise ValueError(f"{MODULE}: prefix: give a non-empty prefix only together with header=")


class CredentialTransport(httpx2.AsyncBaseTransport):
    """Key from ``key`` or ``variable``, added only upstream; bodies over max_bytes are refused."""

    def __init__(
        self,
        *,
        key: str | None = None,
        variable: str | None = None,
        query: str | None = None,
        header: str | None = None,
        prefix: str | None = None,
        max_bytes: int = MAX_RESPONSE_BYTES,
        upstream: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        _placement(query, header, prefix)
        _require_limit(max_bytes)
        self._key = _credential(key, variable)
        self._query = query
        self._header = header
        self._value = self._key if prefix is None else f"{prefix.strip()} {self._key}"
        self._max_bytes = max_bytes
        self._upstream = upstream

    def __repr__(self) -> str:
        return f"{type(self).__name__}(key={HIDDEN})"

    def _sender(self) -> httpx2.AsyncBaseTransport:
        if self._upstream is None:
            self._upstream = EnvironmentTransport()
        return self._upstream

    def _forms(self) -> tuple[str, ...]:
        return (
            self._key,
            urllib.parse.quote(self._key, safe=""),
            urllib.parse.quote_plus(self._key, safe=""),
        )

    def _hidden(self, text: str) -> str:
        for form in self._forms():
            text = text.replace(form, HIDDEN)
        return text

    def _hidden_body(self, body: bytes) -> bytes:
        for form in self._forms():
            body = body.replace(form.encode("utf-8"), HIDDEN.encode("ascii"))
        return body

    def _keyed(self, request: httpx2.Request) -> httpx2.Request:
        url = request.url
        headers = request.headers.copy()
        if self._query is not None:
            url = url.copy_set_param(self._query, self._key)
        if self._header is not None:
            headers[self._header] = self._value
        return httpx2.Request(
            request.method,
            url,
            headers=headers,
            content=request.content,
            extensions=wire_extensions(request.extensions),
        )

    async def _sent(self, request: httpx2.Request) -> httpx2.Response:
        reply = await self._sender().handle_async_request(self._keyed(request))
        try:
            body = self._hidden_body(await _bounded_body(reply, self._max_bytes))
        finally:
            await reply.aclose()
        headers = header_bytes(
            (name, self._hidden(value))
            for name, value in header_text(reply.headers.raw)
            if name not in DECODED_BODY_HEADERS
        )
        return httpx2.Response(reply.status_code, headers=headers, content=body, request=request)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        """Upstream errors are raised again as new ones with the key hidden and no keyed request."""
        failure: Exception | None = None
        try:
            return await self._sent(request)
        except ResponseTooLarge as error:
            failure = ResponseTooLarge(error.limit)
        except httpx2.RequestError as error:
            failure = type(error)(self._hidden(str(error)))
        except ValueError as error:
            failure = ValueError(self._hidden(str(error)))
        except Exception as error:  # noqa: BLE001 -- upstream errors are rewrapped without the credential
            failure = UpstreamError(type(error).__name__, self._hidden(str(error)))
        raise failure

    async def aclose(self) -> None:
        if self._upstream is not None:
            await self._upstream.aclose()


class _SeamTransport(httpx2.AsyncBaseTransport):
    def __init__(self, seam: MediatedHttp, ctx: MediatedContext) -> None:
        self._seam = seam
        self._ctx = ctx

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        return await self._seam._mediate(self._ctx, request)


__all__ = [
    "CredentialTransport",
    "EnvironmentTransport",
    "HttpKind",
    "MediatedHttp",
    "ResponseTooLarge",
    "UpstreamError",
    "origin_of",
]
