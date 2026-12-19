import asyncio

from first_agent import local_model
from tystio.agent.app import App
from tystio.agent.sdk import MODEL_ACTION, Context, MediationDenied, OperationKind


async def main() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    app.model("local", local_model)
    app.model("backup", local_model)

    @app.agent(calls=[(OperationKind.MODEL_CALL, "local", MODEL_ACTION)])
    async def answer(ctx: Context, route: str):
        candidate = await ctx.model(route, {"topic": "refunds"})
        return await ctx.release(candidate)

    try:
        result = await app.arun("answer", route="local")
        print(result.decision, result.value["answer"])
        try:
            await app.arun("answer", route="backup")
        except MediationDenied:
            print("out-of-scope call denied")
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
