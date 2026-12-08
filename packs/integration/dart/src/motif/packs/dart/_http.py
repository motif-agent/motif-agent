from typing import Any

from motif.agent.sdk import Context
from motif.packs.dart import response
from motif.packs.dart.transport import MAX_RESPONSE_BYTES, ORIGIN

HTTP_OK = 200


async def get(ctx: Context, provider: str, path: str, query: dict[str, str]) -> Any:
    client = ctx.http(provider)
    reply = await client.get(ORIGIN + path, params=query)
    if reply.status_code != HTTP_OK:
        raise response.ResponseError(f"http {reply.status_code}", "OpenDART did not answer 200")
    if len(reply.content) > MAX_RESPONSE_BYTES:
        raise response.ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
    try:
        return reply.json()
    except (ValueError, RecursionError):
        raise response.ResponseError("invalid", "the response is not JSON") from None
