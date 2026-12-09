from typing import Any

from motif.agent.bridge import http
from motif.agent.core.digest import strict_json
from motif.agent.sdk import Context
from motif.packs.dart import response
from motif.packs.dart.transport import MAX_RESPONSE_BYTES, ORIGIN

HTTP_OK = 200


async def get(ctx: Context, provider: str, path: str, query: dict[str, str]) -> Any:
    reply = await http.client(ctx, provider).get(ORIGIN + path, params=query)
    if reply.status_code != HTTP_OK:
        raise response.ResponseError(f"http {reply.status_code}", "OpenDART did not answer 200")
    if len(reply.content) > MAX_RESPONSE_BYTES:
        raise response.ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
    try:
        return strict_json(reply.content)
    except (ValueError, RecursionError):
        raise response.ResponseError("invalid", "the response is not JSON") from None
