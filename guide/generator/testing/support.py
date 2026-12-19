from tystio.agent.app import App
from tystio.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult


def build_app(model) -> App:
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    app.model("local", model)

    @app.check("answer.present")
    def answer_present(candidate: dict, evidence: list) -> bool:
        return bool(candidate["answer"].strip())

    @app.agent(
        requires=["answer.present"],
        calls=[(OperationKind.MODEL_CALL, "local", MODEL_ACTION)],
    )
    async def answer(ctx: Context, route: str = "local") -> ReleaseResult:
        candidate = await ctx.model(route, {"question": "refunds"})
        return await ctx.release(candidate)

    return app


async def local_model(request: dict) -> dict:
    return {"answer": "Refunds are accepted within 30 days."}


def agent_app():
    return build_app(local_model).agent_app()
