import asyncio
import re
import secrets
import urllib.parse
from collections.abc import Callable, Collection, Iterator, Mapping
from types import MappingProxyType
from typing import Any, cast

from motif.agent.bridge.contract import (
    HTTP_ACTION,
    TOKEN_FIELD,
    Inspect,
    RequestRefused,
    encoded_reply,
    held_token,
    holding,
    reply_body,
    without_token,
)
from motif.agent.core.digest import strict_json
from motif.agent.core.effects import MediatedContext
from motif.agent.core.mediation.kernel import Adapter, Operation, OperationKind, Route
from motif.agent.sdk.errors import install_hint

MODULE = "bridge/bedrock_boto.py"
REQUEST_TOKEN_BYTES = 16

try:
    from botocore.awsrequest import AWSResponse  # type: ignore[import-untyped]
    from botocore.httpsession import URLLib3Session  # type: ignore[import-untyped]
except ImportError as error:
    raise ImportError(
        f"{MODULE}: botocore: package is not installed; {install_hint('bedrock')}"
    ) from error

BEDROCK_HEADER_PREFIX = "x-amzn-bedrock-"
BEFORE_SEND_EVENT = "before-send.bedrock-runtime"
DEFAULT_PORTS = MappingProxyType({"http": 80, "https": 443})
PARTITION_SUFFIXES = MappingProxyType(
    {"aws": "amazonaws.com", "aws-us-gov": "amazonaws.com", "aws-cn": "amazonaws.com.cn"}
)
ENDPOINT_PREFIXES = ("bedrock-runtime", "bedrock-runtime-fips")
REGION_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
BETA_FIELD = "anthropic_beta"
CONVERSE_FIELDS = "additionalModelRequestFields"
DEFAULT_MEDIATED_BYTES = 32 * 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024

Send = Callable[[Any], Any]


def _origin(url: str) -> str | None:
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS or not parts.hostname:
        return None
    return f"{scheme}://{parts.hostname}:{port or DEFAULT_PORTS[scheme]}"


def _bare_origin(origin: Any) -> str:
    found = _origin(origin) if isinstance(origin, str) else None
    if found is None:
        raise ValueError(f"{MODULE}: origins: each must be an absolute http(s) URL")
    parts = urllib.parse.urlsplit(origin)
    extra = parts.username or parts.password or parts.query or parts.fragment
    if extra or "?" in origin or "#" in origin or parts.path not in {"", "/"}:
        raise ValueError(
            f"{MODULE}: origins: each must be scheme://host[:port], with no user name, password, "
            "path, query or fragment"
        )
    return found


def _checked_origins(origins: Collection[str]) -> frozenset[str]:
    if isinstance(origins, str):
        raise ValueError(f"{MODULE}: origins: pass a collection of origins, not one string")
    checked = frozenset(_bare_origin(origin) for origin in origins)
    if not checked:
        raise ValueError(f"{MODULE}: origins: name at least one upstream origin")
    return checked


def _region_origins(client: Any) -> frozenset[str]:
    """The exact standard and FIPS Bedrock runtime origins of the client's region and partition."""
    meta = getattr(client, "meta", None)
    region = getattr(meta, "region_name", None)
    suffix = PARTITION_SUFFIXES.get(str(getattr(meta, "partition", "")))
    if not isinstance(region, str) or REGION_NAME.fullmatch(region) is None:
        raise ValueError(
            f"{MODULE}: origins: the client has no region to derive the Bedrock endpoints from; "
            "pass origins= with the allowed upstream origins"
        )
    if suffix is None:
        raise ValueError(
            f"{MODULE}: origins: the client's partition has no known Bedrock endpoints; "
            "pass origins= with the allowed upstream origins"
        )
    return frozenset(f"https://{prefix}.{region}.{suffix}:443" for prefix in ENDPOINT_PREFIXES)


def _require_allowed(url: str, origins: frozenset[str] | None) -> None:
    origin = _origin(url)
    if origins is None or origin is None or origin not in origins:
        parts = urllib.parse.urlsplit(url)
        shown = origin or f"{parts.scheme}://{parts.hostname or ''}"
        raise RequestRefused(f"{MODULE}: origin: {shown} is not an allowed upstream")


def _require_limit(max_bytes: int) -> int:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
        raise ValueError(f"{MODULE}: max_bytes: must be a positive whole number of bytes")
    return max_bytes


def _beta_list(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise RequestRefused(f"{MODULE}: {where}: must be a list of strings")
    return value


def _betas(body: Any) -> list[str]:
    """Betas in ``anthropic_beta``, at the top or in Converse ``additionalModelRequestFields``."""
    if not isinstance(body, Mapping):
        return []
    found: list[str] = []
    if BETA_FIELD in body:
        found += _beta_list(body[BETA_FIELD], f"body.{BETA_FIELD}")
    extra = body.get(CONVERSE_FIELDS)
    if isinstance(extra, Mapping) and BETA_FIELD in extra:
        found += _beta_list(extra[BETA_FIELD], f"body.{CONVERSE_FIELDS}.{BETA_FIELD}")
    return sorted(found)


def _too_large(response: Any, limit: int) -> RequestRefused:
    close = getattr(response.raw, "close", None)
    if callable(close):
        close()
    return RequestRefused(f"{MODULE}: response: larger than {limit} bytes")


def _bounded_content(response: Any, limit: int) -> bytes:
    declared = str(response.headers.get("content-length", "")).strip().lstrip("0")
    if declared.isascii() and declared.isdigit():
        if len(declared) > len(str(limit)) or int(declared) > limit:
            raise _too_large(response, limit)
    body = bytearray()
    for chunk in response.raw.stream(READ_CHUNK_BYTES):
        body += chunk
        if len(body) > limit:
            raise _too_large(response, limit)
    return bytes(body)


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
        "betas": _betas(parsed),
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
        origins: Collection[str] | None = None,
        max_bytes: int = DEFAULT_MEDIATED_BYTES,
    ) -> None:
        """Without ``origins`` only the installed client's regional endpoints are allowed."""
        if not resource:
            raise ValueError(f"{MODULE}: resource: must be non-empty")
        self.resource = resource
        self.origins = None if origins is None else _checked_origins(origins)
        self._upstream = send
        self._inspect = inspect
        self._max_bytes = _require_limit(max_bytes)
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
        origins = self.origins if self.origins is not None else _region_origins(client)

        def before_send(request: Any, **_: Any) -> Any:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run_coroutine_threadsafe(
                    self._mediate(ctx, request, upstream, origins), target
                ).result()
            raise RuntimeError(
                f"{MODULE}: thread: call boto3 from a worker thread such as asyncio.to_thread"
            )

        client.meta.events.register(BEFORE_SEND_EVENT, before_send)
        return client

    async def _mediate(
        self,
        ctx: MediatedContext,
        request: Any,
        upstream: Send | None = None,
        origins: frozenset[str] | None = None,
    ) -> Any:
        _require_allowed(request.url, self.origins if origins is None else origins)
        token = secrets.token_hex(REQUEST_TOKEN_BYTES)
        described = _described(token, request)
        self._pending[token] = (request, upstream or self._upstream or URLLib3Session().send)
        try:
            with holding(token):
                reply = await ctx.invoke(*self.route, without_token(described))
        finally:
            self._pending.pop(token, None)
        return AWSResponse(
            request.url,
            reply["status"],
            {name: value for name, value in reply["headers"]},
            _ReplayedBody(reply_body(reply)),
        )

    async def _send(self, content: bytes, operation: Operation) -> bytes:
        described = strict_json(content)
        token = held_token(described)
        pending = None if token is None else self._pending.get(token)
        if pending is None:
            raise RequestRefused(f"{MODULE}: request: no pending request for this operation")
        request, upstream = pending
        if self._inspect is not None:
            self._inspect({**described, TOKEN_FIELD: token})
        request.stream_output = True
        response = await asyncio.to_thread(upstream, request)
        body = await asyncio.to_thread(_bounded_content, response, self._max_bytes)
        return encoded_reply(response.status_code, response.headers.items(), body)
