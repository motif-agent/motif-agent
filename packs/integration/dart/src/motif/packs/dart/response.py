"""OpenDART response bodies: the status, the rows, their fields and ``ResponseError``."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

MODULE = "packs/dart/response.py"
INVALID = "invalid"
MAX_QUOTED = 20
OK = "000"
NO_DATA = "013"
STATUSES = MappingProxyType(
    {
        "000": "normal",
        "010": "unregistered key",
        "011": "key not usable",
        "012": "address not allowed",
        "013": "no data",
        "014": "file does not exist",
        "020": "request limit exceeded",
        "021": "too many companies requested",
        "100": "invalid field value",
        "101": "inappropriate access",
        "800": "system maintenance",
        "900": "undefined error",
        "901": "key expired",
    }
)


class ResponseError(RuntimeError):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(f"{MODULE}: status {status}: {message}")
        self.status = status
        self.message = message


def extract(payload: Any) -> list[Mapping[str, Any]]:
    """The rows of a response; ``[]`` for status ``013``; ``ResponseError`` otherwise."""
    if not isinstance(payload, Mapping) or not isinstance(payload.get("status"), str):
        raise ResponseError(INVALID, "the response has no status")
    status = payload["status"]
    if status == NO_DATA:
        return []
    if status != OK:
        message = payload.get("message")
        if not isinstance(message, str) or not message:
            message = STATUSES.get(status, "unknown status")
        raise ResponseError(status, message)
    rows = payload.get("list", [])
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise ResponseError(status, "the response list is not a list of objects")
    return rows


def malformed(name: str, value: object, problem: str) -> ResponseError:
    """A ``ResponseError`` for a field; text is quoted up to ``MAX_QUOTED``, others by type."""
    shown = repr(value[:MAX_QUOTED]) if isinstance(value, str) else f"{type(value).__name__} value"
    return ResponseError(INVALID, f"{name}: {shown} {problem}")


def text(row: Mapping[str, Any], name: str) -> str | None:
    """The stripped text of a field; ``None`` when it is absent, null or blank."""
    value = row.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise malformed(name, value, "is not text")
    return value.strip() or None


def required(row: Mapping[str, Any], name: str) -> str:
    """The stripped text of a field that identifies the row; ``ResponseError`` when missing."""
    value = text(row, name)
    if value is None:
        raise ResponseError(INVALID, f"{name}: is missing from a row")
    return value


__all__ = ["NO_DATA", "OK", "STATUSES", "ResponseError", "extract"]
