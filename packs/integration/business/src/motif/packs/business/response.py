"""Business status service bodies: the rows, their fields and ``ResponseError``."""

import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

MODULE = "packs/business/response.py"
INVALID = "invalid"
OK = "OK"
MAX_QUOTED = 20
MAX_STATUS = 40
DAY = re.compile(r"[0-9]{8}")


class ResponseError(RuntimeError):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(f"{MODULE}: status {status}: {message}")
        self.status = status
        self.message = message


def malformed(name: str, value: object, problem: str) -> ResponseError:
    """A ``ResponseError`` for a field; text is quoted up to ``MAX_QUOTED``, others by type."""
    shown = repr(value[:MAX_QUOTED]) if isinstance(value, str) else f"{type(value).__name__} value"
    return ResponseError(INVALID, f"{name}: {shown} {problem}")


def extract(payload: Any) -> list[Mapping[str, Any]]:
    """The ``data`` rows of a response whose ``status_code`` is ``OK``; ResponseError otherwise."""
    if not isinstance(payload, Mapping) or not isinstance(payload.get("status_code"), str):
        raise ResponseError(INVALID, "the response has no status_code")
    status = payload["status_code"]
    if status != OK:
        raise ResponseError(status[:MAX_STATUS], "the service refused the request")
    rows = payload.get("data")
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise ResponseError(INVALID, "the data is not a list of objects")
    return rows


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


def day(row: Mapping[str, Any], name: str) -> date | None:
    """A ``YYYYMMDD`` date; blank is ``None``."""
    value = text(row, name)
    if value is None:
        return None
    if not DAY.fullmatch(value):
        raise malformed(name, value, "is not a YYYYMMDD date")
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError:
        raise malformed(name, value, "is not a calendar date") from None


__all__ = ["OK", "ResponseError", "extract"]
