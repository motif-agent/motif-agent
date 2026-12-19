import asyncio

import httpx2

from tystio.agent.app import App
from tystio.agent.bridge.proxy import model_proxy
from tystio.agent.sdk import Context

seen_keys: list[str] = []


def anthropic_stand_in(request: httpx2.Request) -> httpx2.Response:
    seen_keys.append(request.headers["x-api-key"])
    return httpx2.Response(200, json={"content": [{"type": "text", "text": "hello"}]})


async def main() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    anthropic = app.provider(
        "anthropic",
        origins=["https://api.anthropic.com"],
        kind="model",
        transport=httpx2.MockTransport(anthropic_stand_in),
    )

    @app.agent()
    async def ask(ctx: Context) -> list:
        statuses = []
        async with model_proxy(anthropic, ctx, api_key="sk-real-key") as endpoint:
            async with httpx2.AsyncClient(base_url=endpoint.base_url) as client:
                for token in (endpoint.environment["ANTHROPIC_API_KEY"], "guessed"):
                    reply = await client.post(
                        "/v1/messages", headers={"x-api-key": token}, json={"model": "claude"}
                    )
                    statuses.append(reply.status_code)
        return statuses

    try:
        print("statuses", await app.arun("ask"))
        print("upstream saw", seen_keys)
    finally:
        await app.aclose()


asyncio.run(main())
