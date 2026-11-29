import json
import re
from collections.abc import Sequence
from typing import Any

from motif.agent.sdk import (
    Context,
    Diagnostic,
    OperationKind,
    ReleaseResult,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
    agent,
    block,
    register,
)

NO_PHONE = "support.no_phone_number"
PHONE = re.compile(r"\d{2,3}-\d{3,4}-\d{4}")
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


@agent(requires=[NO_PHONE])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    return await ctx.release({"answer": await draft_answer(ctx, question)})


class NoPhoneNumber:
    verifier_id = "no-phone-number"
    verifier_version = "1"
    dimension_id = NO_PHONE

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        answer = json.loads(subject.content)["answer"]
        if PHONE.search(answer):
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("phone_number_found", "answer", "전화번호 형식 발견"),)
            )
        return VerificationResult(Verdict.PASS)
