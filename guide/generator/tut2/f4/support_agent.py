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
    register,
)

NO_PHONE = "support.no_phone_number"
PHONE = re.compile(r"\d{2,3}-\d{3,4}-\d{4}")
HANDBOOK = {"E1": "연차휴가는 입사 1년 후 15일이 부여된다."}


@register("handbook", "search")
async def search_handbook(query: str) -> dict[str, Any]:
    return {"evidence": [text for text in HANDBOOK.values() if query in text]}


@agent(requires=[NO_PHONE])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    found = await search_handbook(ctx, f"{ctx.run_id}:search", "연차")
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL,
        "support-model",
        "complete",
        {"question": question, "evidence": found["evidence"]},
    )
    return await ctx.release({"answer": reply["text"]})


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
