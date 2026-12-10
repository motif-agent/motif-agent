import base64
import binascii
import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote_plus

from motif.agent.core.digest import JsonRefused, strict_json
from motif.agent.core.text import shortened

Redactor = Callable[[str], str]

REDACTION_FAILED = "[withheld: redaction failed]"
WITHHELD = "[withheld]"
AMBIGUOUS_JSON = "[withheld: JSON that does not have one reading]"
QUERY_SEPARATOR = "&"
QUERY_ASSIGNMENT = "="
QUERY_START = "?"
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
    "authorization",
    "signature",
    "sig",
    "credential",
    "session",
    "cookie",
)
WHOLE_WORD_CREDENTIAL_PARTS = frozenset({"auth", "authorization", "signature", "sig"})
COMPOUND_CREDENTIAL_PARTS = tuple(
    part for part in CREDENTIAL_NAME_PARTS if part not in WHOLE_WORD_CREDENTIAL_PARTS
)
NAME_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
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


def observable(raw: bytes | str, *redactors: Redactor | None, max_chars: int) -> str:
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return shortened(f"[withheld: {len(raw)} bytes that are not UTF-8 text]", max_chars)
    else:
        text = raw
    try:
        parsed = strict_json(text)
    except (JsonRefused, RecursionError):
        return shortened(AMBIGUOUS_JSON, max_chars)
    except ValueError:
        parsed = None
    try:
        if isinstance(parsed, dict | list | str):
            text = json.dumps(_projected(parsed, redactors), ensure_ascii=False)
        return shortened(_apply(text, redactors), max_chars)
    except (_RedactionFailed, RecursionError):
        return shortened(REDACTION_FAILED, max_chars)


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
        shown = _apply(key, redactors)
        if name == HEADERS_FIELD:
            projected[shown] = _projected(_safe_headers(item), redactors)
        elif name == QUERY_FIELD:
            projected[shown] = _projected(_safe_query(item), redactors)
        elif _credential_key(key):
            projected[shown] = WITHHELD
        else:
            projected[shown] = _projected(item, redactors)
    return projected


def withheld(value: Any) -> Any:
    """The JSON value with values under credential-like names and unsafe headers withheld."""
    return _projected(value, ())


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
        parsed = strict_json(text)
    except (JsonRefused, RecursionError):
        return AMBIGUOUS_JSON
    except ValueError:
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


def _credential_word(word: str) -> bool:
    return word in WHOLE_WORD_CREDENTIAL_PARTS or word.endswith(COMPOUND_CREDENTIAL_PARTS)


def _credential_key(name: str) -> bool:
    """Whether a word of the name, split at separators and camelCase, is a credential part."""
    return any(_credential_word(word.lower()) for word in NAME_WORD.findall(name))


def _credential_name(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in CREDENTIAL_NAME_PARTS)


def _safe_query_item(item: Any) -> Any:
    if not _pair(item):
        return WITHHELD
    return [item[0], WITHHELD] if _credential_name(item[0]) else list(item)


def _safe_query_text(query: str) -> str:
    parts: list[str] = []
    for part in query.split(QUERY_SEPARATOR):
        name, assignment, _ = part.partition(QUERY_ASSIGNMENT)
        if assignment and _credential_name(unquote_plus(name.lstrip(QUERY_START))):
            parts.append(f"{name}{QUERY_ASSIGNMENT}{WITHHELD}")
        else:
            parts.append(part)
    return QUERY_SEPARATOR.join(parts)


def _safe_query(query: Any) -> Any:
    if isinstance(query, dict):
        return {k: WITHHELD if _credential_name(str(k)) else v for k, v in query.items()}
    if isinstance(query, list):
        return [_safe_query_item(item) for item in query]
    if isinstance(query, str):
        return _safe_query_text(query)
    return query


__all__ = [
    "AMBIGUOUS_JSON",
    "REDACTION_FAILED",
    "WITHHELD",
    "Redactor",
    "observable",
    "redacted",
    "withheld",
]
