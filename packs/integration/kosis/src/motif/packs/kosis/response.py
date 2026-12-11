"""KOSIS response bodies: the rows, their fields and ``ResponseError``."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from motif.packs.kosis._shared.checks import is_count

MODULE = "packs/kosis/response.py"
INVALID = "invalid"
MAX_QUOTED = 20
NO_DATA = "30"
STATUSES = MappingProxyType(
    {
        "10": "the key is missing",
        "11": "the key has expired",
        "20": "a required parameter is missing",
        "21": "a parameter is not valid",
        "30": "no data",
        "31": "the result is larger than 40,000 cells",
        "40": "the call limit is reached",
        "41": "the row limit is reached",
        "42": "use is limited for this user",
        "50": "server error",
    }
)


class ResponseError(RuntimeError):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(f"{MODULE}: status {status}: {message}")
        self.status = status
        self.message = message


def malformed(name: str, value: object, problem: str) -> ResponseError:
    """A ``ResponseError`` for a field; text is quoted up to ``MAX_QUOTED``, others by type."""
    shown = repr(value[:MAX_QUOTED]) if isinstance(value, str) else f"{type(value).__name__} value"
    return ResponseError(INVALID, f"{name}: {shown} {problem}")


def _refused(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    code = payload.get("err")
    if is_count(code):
        code = str(code)
    if not isinstance(code, str) or not code:
        raise ResponseError(INVALID, "the response is neither rows nor an error")
    if code == NO_DATA:
        return []
    message = payload.get("errMsg")
    if not isinstance(message, str) or not message:
        message = STATUSES.get(code, "unknown status")
    raise ResponseError(code, message)


def extract(payload: Any) -> list[Mapping[str, Any]]:
    """The rows of a response; ``[]`` for error ``30``; ``ResponseError`` for other errors."""
    if isinstance(payload, Mapping):
        return _refused(payload)
    if not isinstance(payload, list) or not all(isinstance(row, Mapping) for row in payload):
        raise ResponseError(INVALID, "the response is not a list of objects")
    return payload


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


__all__ = ["NO_DATA", "STATUSES", "ResponseError", "extract"]
