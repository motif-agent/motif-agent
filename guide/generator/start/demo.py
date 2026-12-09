import asyncio
import json
from collections.abc import Sequence

from motif.agent.sdk import Runtime, Snapshot, Verdict, VerificationResult, verifier


async def local_model(request: dict) -> dict:
    return {"answer": request["topic"]}


@verifier("answer.present", verifier_id="nonempty")
def nonempty(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    answer = json.loads(subject.content)["answer"]
    return VerificationResult(Verdict.PASS if answer.strip() else Verdict.FAIL)


async def main() -> None:
    runtime = Runtime.development(
        models={"local": local_model},
        verifiers=[nonempty],
        require=["answer.present"],
    )
    try:
        for run_id, topic in [("first-run", "refunds"), ("second-run", "")]:
            async with runtime.run(run_id) as ctx:
                candidate = await ctx.model("local", {"topic": topic})
                result = await ctx.release(candidate)
                print(result.decision, result.reason)
    finally:
        await runtime.aclose()


asyncio.run(main())
