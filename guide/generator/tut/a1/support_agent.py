from motif.agent.sdk import Context, OperationKind, ReleaseResult, agent


@agent
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "support-model", "complete", {"question": question}
    )
    return await ctx.release({"answer": reply["text"]})
