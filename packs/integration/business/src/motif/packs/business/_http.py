import re
from collections.abc import Mapping
from typing import Any

from motif.agent.bridge import http
from motif.agent.core.digest import strict_json
from motif.agent.sdk import Context
from motif.agent.sdk.errors import install_hint
from motif.packs.business import response
from motif.packs.business.transport import MAX_RESPONSE_BYTES, ORIGIN

MODULE = "packs/business/_http.py"

try:
    import httpx2  # noqa: F401 -- imported only to check that the extra is installed
except ModuleNotFoundError as error:
    raise ModuleNotFoundError(
        f"{MODULE}: httpx2: package is not installed; {install_hint('business')}",
        name="httpx2",
    ) from error

HTTP_OK = 200
REFUSAL = re.compile(r"[A-Z_]{1,40}")


def _json(content: bytes) -> Any:
    try:
        return strict_json(content)
    except (ValueError, RecursionError):
        raise response.ResponseError("invalid", "the response is not JSON") from None


def _refusal(content: bytes) -> str:
    try:
        payload = _json(content)
    except response.ResponseError:
        return "the service did not answer 200"
    code = payload.get("status_code") if isinstance(payload, Mapping) else None
    if isinstance(code, str) and REFUSAL.fullmatch(code):
        return code
    return "the service did not answer 200"


async def post(ctx: Context, provider: str, path: str, body: dict[str, Any]) -> Any:
    reply = await http.client(ctx, provider).post(ORIGIN + path, json=body)
    if len(reply.content) > MAX_RESPONSE_BYTES:
        raise response.ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
    if reply.status_code != HTTP_OK:
        raise response.ResponseError(f"http {reply.status_code}", _refusal(reply.content))
    return _json(reply.content)
