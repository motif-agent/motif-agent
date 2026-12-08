"""OpenDART response envelopes: ``status`` ``000`` is success and ``013`` is no data.

``extract(payload)`` gives the rows of a response's ``list``, an empty list for ``013``, and
raises ``ResponseError`` for every other status, such as ``010`` (unregistered key) or ``020``
(request limit exceeded).
"""

from collections.abc import Mapping
from typing import Any

MODULE = "packs/dart/response.py"
OK = "000"
NO_DATA = "013"
STATUSES = {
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


class ResponseError(RuntimeError):
    """OpenDART refused the request or answered with something that is not its envelope."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(f"{MODULE}: status {status}: {message}")
        self.status = status
        self.message = message


def extract(payload: Any) -> list[Mapping[str, Any]]:
    """The rows of a response; ``[]`` for status ``013``; ``ResponseError`` otherwise."""
    if not isinstance(payload, Mapping) or not isinstance(payload.get("status"), str):
        raise ResponseError("invalid", "the response has no status")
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


__all__ = ["NO_DATA", "OK", "STATUSES", "ResponseError", "extract"]
