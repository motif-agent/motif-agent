import re
from collections.abc import Sequence
from typing import Any

from motif.agent.bridge import http
from motif.agent.core.digest import strict_json
from motif.agent.sdk import Context
from motif.agent.sdk.errors import install_hint
from motif.packs.kosis import response
from motif.packs.kosis.transport import MAX_RESPONSE_BYTES, ORIGIN

MODULE = "packs/kosis/_http.py"

try:
    import httpx2  # noqa: F401 -- imported only to check that the extra is installed
except ModuleNotFoundError as error:
    raise ModuleNotFoundError(
        f"{MODULE}: httpx2: package is not installed; {install_hint('kosis')}",
        name="httpx2",
    ) from error

HTTP_OK = 200
EVERY = "ALL"
MAX_CODES = 100
CODE = re.compile(r"[A-Za-z0-9_.-]{1,40}")
COMMON = (("method", "getList"), ("format", "json"), ("jsonVD", "Y"))


def code(module: str, field: str, value: object) -> str:
    if not isinstance(value, str) or not CODE.fullmatch(value):
        raise ValueError(f"{module}: {field}: {value!r} must be 1 to 40 letters, digits, '_.-'")
    return value


def codes(module: str, field: str, values: Sequence[str]) -> str:
    """``ALL`` alone, or codes joined by spaces, which the query sends as ``+``."""
    if isinstance(values, str) or not isinstance(values, Sequence):
        raise ValueError(f"{module}: {field}: give the codes as a sequence, such as ['ALL']")
    if not 1 <= len(values) <= MAX_CODES:
        raise ValueError(f"{module}: {field}: give 1 to {MAX_CODES} codes")
    if EVERY in values and len(values) > 1:
        raise ValueError(f"{module}: {field}: {EVERY} stands alone")
    return " ".join(code(module, field, value) for value in values)


async def get(ctx: Context, provider: str, path: str, query: dict[str, str]) -> Any:
    reply = await http.client(ctx, provider).get(ORIGIN + path, params=query)
    if reply.status_code != HTTP_OK:
        raise response.ResponseError(f"http {reply.status_code}", "KOSIS did not answer 200")
    if len(reply.content) > MAX_RESPONSE_BYTES:
        raise response.ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
    try:
        return strict_json(reply.content)
    except (ValueError, RecursionError):
        raise response.ResponseError("invalid", "the response is not JSON") from None
