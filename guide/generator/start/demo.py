import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult


async def local_model(request: dict) -> dict:
    return {"answer": request["topic"]}


async def main() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    app.model("local", local_model)

    @app.check("answer.present")
    def answer_present(candidate: dict, evidence: list) -> bool:
        return bool(candidate["answer"].strip())

    @app.agent(
        requires=["answer.present"],
        calls=[(OperationKind.MODEL_CALL, "local", MODEL_ACTION)],
    )
    async def answer(ctx: Context, topic: str) -> ReleaseResult:
        candidate = await ctx.model("local", {"topic": topic})
        return await ctx.release(candidate)

    try:
        for topic in ("refunds", ""):
            result = await app.arun("answer", topic=topic)
            print(result.decision, result.reason)
    finally:
        await app.aclose()


asyncio.run(main())
