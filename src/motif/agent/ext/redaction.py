"""The one redaction step for every observability path.

Span attributes written by the OpenTelemetry bridge (``observe`` values and recorded call
exchanges) and the failure text a replay Recorder keeps all go through ``redacted`` or
``observable`` here, so they are treated the same way:

- the caller's ``redact`` functions run on text, never on an encoded form of it: a bridge
  reply carries its body base64-encoded, and ``observable`` decodes it first;
- a value that cannot be shown as text (a body that is not UTF-8) is replaced by a marker
  giving its size and content type;
- headers are kept only when they are on ``SAFE_HEADERS``, and query parameters whose name
  looks like a credential lose their value;
- when a ``redact`` function raises or returns something other than text, the whole value
  is replaced by ``REDACTION_FAILED``: the original is never emitted.
"""

import base64
import binascii
import json
from collections.abc import Callable
from typing import Any

Redactor = Callable[[str], str]

REDACTION_FAILED = "[withheld: redaction failed]"
WITHHELD = "[withheld]"
TRUNCATION_MARK = "…"
SAFE_HEADERS = frozenset(
    {"content-type", "content-length", "content-language", "retry-after", "x-request-id"}
)
CREDENTIAL_NAME_PARTS = (
    "key",
    "token",
    "secret",
    "password",
    "passwd",
    "auth",
    "signature",
    "sig",
    "credential",
    "session",
    "cookie",
)
HEADERS_FIELD = "headers"
QUERY_FIELD = "query"
REPLY_FIELDS = frozenset({"status", "headers", "body"})


class _RedactionFailed(Exception): ...


def _apply(text: str, redactors: tuple[Redactor | None, ...]) -> str:
    for redact in redactors:
        if redact is None:
            continue
        try:
            text = redact(text)
        except Exception as error:
            raise _RedactionFailed from error
        if not isinstance(text, str):
            raise _RedactionFailed
    return text


def redacted(text: str, *redactors: Redactor | None) -> str:
    try:
        return _apply(text, redactors)
    except _RedactionFailed:
        return REDACTION_FAILED


def bounded(text: str, max_chars: int) -> str:
    return text if len(text) <= max_chars else text[: max_chars - 1] + TRUNCATION_MARK


def observable(raw: bytes | str, *redactors: Redactor | None, max_chars: int) -> str:
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return bounded(f"[withheld: {len(raw)} bytes that are not UTF-8 text]", max_chars)
    else:
        text = raw
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        parsed = None
    try:
        if isinstance(parsed, dict | list):
            text = json.dumps(_projected(parsed, redactors), ensure_ascii=False)
        return bounded(_apply(text, redactors), max_chars)
    except (_RedactionFailed, RecursionError):
        return bounded(REDACTION_FAILED, max_chars)


def _projected(value: Any, redactors: tuple[Redactor | None, ...]) -> Any:
    if isinstance(value, str):
        return _apply(value, redactors)
    if isinstance(value, list):
        return [_projected(item, redactors) for item in value]
    if not isinstance(value, dict):
        return value
    if _is_reply(value):
        return _reply(value, redactors)
    projected: dict[str, Any] = {}
    for key, item in value.items():
        name = key.lower()
        if name == HEADERS_FIELD:
            projected[key] = _projected(_safe_headers(item), redactors)
        elif name == QUERY_FIELD:
            projected[key] = _projected(_safe_query(item), redactors)
        else:
            projected[key] = _projected(item, redactors)
    return projected


def _is_reply(value: dict[str, Any]) -> bool:
    return (
        set(value) == REPLY_FIELDS
        and isinstance(value["status"], int)
        and isinstance(value["headers"], list)
        and isinstance(value["body"], str)
    )


def _reply(value: dict[str, Any], redactors: tuple[Redactor | None, ...]) -> dict[str, Any]:
    headers = _safe_headers(value["headers"])
    try:
        body = base64.b64decode(value["body"], validate=True)
    except (binascii.Error, ValueError):
        return {
            "status": value["status"],
            "headers": _projected(headers, redactors),
            "body": WITHHELD,
        }
    return {
        "status": value["status"],
        "headers": _projected(headers, redactors),
        "body": _body(body, _content_type(headers), redactors),
    }


def _body(body: bytes, content_type: str, redactors: tuple[Redactor | None, ...]) -> Any:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return f"[withheld: {len(body)} bytes of {content_type or 'unknown content type'}]"
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        return _apply(text, redactors)
    return _projected(parsed, redactors)


def _content_type(headers: list[Any]) -> str:
    for pair in headers:
        if str(pair[0]).lower() == "content-type":
            return str(pair[1])
    return ""


def _pair(item: Any) -> bool:
    return isinstance(item, list | tuple) and len(item) == 2 and isinstance(item[0], str)


def _safe_headers(headers: Any) -> Any:
    if isinstance(headers, dict):
        return {k: v for k, v in headers.items() if str(k).lower() in SAFE_HEADERS}
    if isinstance(headers, list):
        return [
            list(item) if _pair(item) else item
            for item in headers
            if (_pair(item) and item[0].lower() in SAFE_HEADERS)
            or (isinstance(item, str) and item.lower() in SAFE_HEADERS)
        ]
    return []


def _credential_name(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in CREDENTIAL_NAME_PARTS)


def _safe_query(query: Any) -> Any:
    if isinstance(query, dict):
        return {k: WITHHELD if _credential_name(str(k)) else v for k, v in query.items()}
    if isinstance(query, list):
        return [
            [item[0], WITHHELD] if _pair(item) and _credential_name(item[0]) else item
            for item in query
        ]
    return query
