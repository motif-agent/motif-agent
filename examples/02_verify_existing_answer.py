import asyncio
import json
from collections.abc import Sequence

from motif.agent.sdk import OutputGate, Snapshot, Verdict, VerificationResult, verifier


def existing_service(question: str) -> dict[str, str]:
    answers = {"refunds": "Refunds are available for 30 days.", "warranty": ""}
    return {"answer": answers.get(question, "")}


@verifier("answer.present")
def answer_present(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    answer = json.loads(subject.content).get("answer")
    passed = isinstance(answer, str) and bool(answer.strip())
    return VerificationResult(Verdict.PASS if passed else Verdict.FAIL)


async def main() -> None:
    gate = OutputGate(verifiers=[answer_present])
    try:
        for question in ("refunds", "warranty"):
            result = await gate.acheck(existing_service(question))
            if result.released and result.value is not None:
                print(question, "released:", result.value["answer"])
            else:
                print(question, "withheld:", result.decision.value, result.reason)
    finally:
        await gate.runtime.aclose()


if __name__ == "__main__":
    asyncio.run(main())
