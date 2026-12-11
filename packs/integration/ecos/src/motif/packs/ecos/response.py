"""ECOS response bodies: the rows of a service, their fields and ``ResponseError``."""

import re
from collections.abc import Mapping
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from motif.packs.ecos._shared.checks import is_count

MODULE = "packs/ecos/response.py"
INVALID = "invalid"
MAX_QUOTED = 20
MAX_WHOLE = 10**9
NO_DATA = "INFO-200"
WHOLE = re.compile(r"[0-9]{1,9}")
NUMBER = re.compile(r"-?[0-9]{1,30}(?:\.[0-9]{1,30})?")
STATUSES = MappingProxyType(
    {
        "INFO-100": "the key is not valid",
        "INFO-200": "no data",
        "ERROR-100": "a required value is missing",
        "ERROR-101": "the date does not match the cycle",
        "ERROR-200": "the file type is missing or not valid",
        "ERROR-300": "the row range is missing",
        "ERROR-301": "the row range is not a number",
        "ERROR-400": "the search took longer than 60 seconds",
        "ERROR-500": "server error",
        "ERROR-600": "database connection error",
        "ERROR-601": "SQL error",
        "ERROR-602": "too many calls; use is limited for now",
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


def _refused(result: object) -> tuple[list[Mapping[str, Any]], int]:
    if not isinstance(result, Mapping) or not isinstance(result.get("CODE"), str):
        raise ResponseError(INVALID, "the RESULT has no CODE")
    code = result["CODE"]
    if code == NO_DATA:
        return [], 0
    message = result.get("MESSAGE")
    if not isinstance(message, str) or not message:
        message = STATUSES.get(code, "unknown status")
    raise ResponseError(code, message)


def _total(value: object) -> int:
    if isinstance(value, str) and WHOLE.fullmatch(value):
        return int(value)
    if is_count(value) and 0 <= value < MAX_WHOLE:
        return value
    raise malformed("list_total_count", value, f"is not a whole number below {MAX_WHOLE}")


def extract(payload: Any, service: str) -> tuple[list[Mapping[str, Any]], int]:
    """The rows and total count of ``service``; ``INFO-200`` gives none; ResponseError otherwise."""
    if not isinstance(payload, Mapping):
        raise ResponseError(INVALID, "the response is not an object")
    if "RESULT" in payload:
        return _refused(payload["RESULT"])
    body = payload.get(service)
    if not isinstance(body, Mapping):
        raise ResponseError(INVALID, f"the response has no {service} object")
    rows = body.get("row")
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise ResponseError(INVALID, "the rows are not a list of objects")
    return rows, _total(body.get("list_total_count"))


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


def number(row: Mapping[str, Any], name: str) -> Decimal | None:
    """A plain decimal such as ``-1.25``; blank is ``None``, not zero; anything else is refused."""
    value = text(row, name)
    if value is None:
        return None
    if not NUMBER.fullmatch(value):
        raise malformed(name, value, "is not a plain decimal number")
    return Decimal(value)


__all__ = ["NO_DATA", "STATUSES", "ResponseError", "extract"]
