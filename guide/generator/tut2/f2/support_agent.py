import json
import re

from motif.agent.sdk import (
    Context,
    OperationKind,
    ReleaseResult,
    Snapshot,
    Verdict,
    agent,
    verifier,
)

NO_PHONE = "support.no_phone_number"
PHONE = re.compile(r"\d{2,3}-\d{3,4}-\d{4}")


@agent(requires=[NO_PHONE])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "support-model", "complete", {"question": question}
    )
    return await ctx.release({"answer": reply["text"]})


@verifier(NO_PHONE, verifier_id="no-phone-number")
def no_phone_number(subject: Snapshot, evidence: list[Snapshot]) -> Verdict:
    answer = json.loads(subject.content)["answer"]
    return Verdict.FAIL if PHONE.search(answer) else Verdict.PASS
