import asyncio
import json

from tystio.agent.sdk import OutputGate, Verdict, VerificationResult, verifier


@verifier("answer.present")
def answer_present(subject, evidence):
    answer = json.loads(subject.content).get("answer")
    passed = isinstance(answer, str) and bool(answer.strip())
    return VerificationResult(Verdict.PASS if passed else Verdict.FAIL)


async def main() -> None:
    gate = OutputGate(verifiers=[answer_present])
    try:
        for candidate in ({"answer": "Returns within 30 days"}, {"answer": ""}):
            result = await gate.acheck(candidate)
            if result.released:
                print(result.value["answer"])
            else:
                print(result.decision, result.reason)
    finally:
        await gate.runtime.aclose()


if __name__ == "__main__":
    asyncio.run(main())
