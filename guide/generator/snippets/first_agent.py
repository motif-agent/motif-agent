import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import Context, ReleaseDecision, ReleaseResult


async def local_model(request: dict) -> dict:
    return {"answer": request["topic"]}


async def main() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    app.model("local", local_model)

    @app.agent
    async def answer(ctx: Context, topic: str) -> ReleaseResult:
        candidate = await ctx.model("local", {"topic": topic})
        return await ctx.release(candidate)

    try:
        result = await app.arun("answer", topic="refunds")
        if result.decision is ReleaseDecision.RELEASE:
            print(result.value["answer"])
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
