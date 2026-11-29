import json
import re
from collections.abc import Sequence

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
)

NO_PHONE = "support.no_phone_number"
PHONE = re.compile(r"\d{2,3}-\d{3,4}-\d{4}")


@agent(requires=[NO_PHONE])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "support-model", "complete", {"question": question}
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
