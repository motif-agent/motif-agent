from typing import Any

from motif.agent.app.http import HttpHandle
from motif.agent.sdk import Context
from motif.packs.dart import response
from motif.packs.dart.transport import ORIGIN


async def get(ctx: Context, provider: str, path: str, query: dict[str, str]) -> Any:
    # The client is the provider's mediated one: the request is permission-checked and
    # audited as a model_call on '<provider>.http', and the provider's transport adds the key.
    client = HttpHandle(provider).client(ctx)
    reply = await client.get(ORIGIN + path, params=query)
    if reply.status_code != 200:
        raise response.ResponseError(f"http {reply.status_code}", "OpenDART did not answer 200")
    try:
        return reply.json()
    except ValueError:
        raise response.ResponseError("invalid", "the response is not JSON") from None
