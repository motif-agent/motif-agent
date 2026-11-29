from typing import Any

from motif.agent.blocks.mask_pii import PiiVerifier, mask_pii
from motif.agent.sdk import Context, OperationKind, ReleaseResult, agent, block, register

NO_PII = "support.no_pii"
HANDBOOK = {"E1": "연차휴가는 입사 1년 후 15일이 부여된다."}


@register("handbook", "search")
async def search_handbook(query: str) -> dict[str, Any]:
    return {"evidence": [text for text in HANDBOOK.values() if query in text]}


@block(
    role="draft",
    calls=[
        (OperationKind.MODEL_CALL, "support-model", "complete"),
        (OperationKind.TOOL_CALL, "handbook", "search"),
    ],
)
async def draft_answer(ctx: Context, question: str) -> str:
    found = await search_handbook(ctx, f"{ctx.run_id}:search", "연차")
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL,
        "support-model",
        "complete",
        {"question": question, "evidence": found["evidence"]},
    )
    return str(reply["text"])


@agent(requires=[NO_PII])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    masked = await mask_pii(ctx, question)
    return await ctx.release({"answer": await draft_answer(ctx, masked.text)})


no_pii = PiiVerifier(NO_PII)
