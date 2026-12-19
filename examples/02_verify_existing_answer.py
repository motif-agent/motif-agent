import asyncio
import json
from collections.abc import Sequence

from tystio.agent.sdk import OutputGate, Snapshot, Verdict, VerificationResult, verifier

POLICIES = {
    "refunds": "Refunds are available for 30 days.",
    "shipping": "Orders ship within 2 business days.",
}
DRAFTS = {
    "refunds": "Refunds are available for 30 days.",
    "shipping": "Orders ship the same day.",
    "warranty": "Every product has a 5 year warranty.",
}
TICKET_NOTES: list[str] = []


def existing_agent(question: str) -> tuple[dict[str, str], list[str]]:
    sources = [POLICIES[question]] if question in POLICIES else []
    TICKET_NOTES.append(question)
    return {"answer": DRAFTS[question]}, sources


@verifier("answer.quoted")
def answer_quoted(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if not evidence:
        return VerificationResult(Verdict.UNKNOWN)
    answer = json.loads(subject.content)["answer"]
    quoted = any(answer in json.loads(source.content) for source in evidence)
    return VerificationResult(Verdict.PASS if quoted else Verdict.FAIL)


async def main() -> None:
    gate = OutputGate(verifiers=[answer_quoted])
    try:
        for question in ("refunds", "shipping", "warranty"):
            answer, sources = existing_agent(question)
            result = await gate.acheck(answer, evidence=sources)
            if result.released and result.value is not None:
                print(question, "released:", result.value["answer"])
            else:
                print(question, "withheld:", result.decision.value, result.reason)
        print("ticket notes written before the gate:", TICKET_NOTES)
    finally:
        await gate.aclose()


if __name__ == "__main__":
    asyncio.run(main())
