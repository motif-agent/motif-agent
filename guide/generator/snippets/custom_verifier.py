import asyncio
import json
from collections.abc import Sequence

from motif.agent.core.assurance.receipt import VerificationMethod
from motif.agent.sdk import (
    Diagnostic,
    OutputGate,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
)


class RefundWindow:
    verifier_id = "refund_window"
    verifier_version = "1"
    dimension_id = "refund.window"
    method = VerificationMethod.DETERMINISTIC
    independent_of_generator = True

    def __init__(self, allowed_days: int) -> None:
        self.allowed_days = allowed_days

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        days = json.loads(subject.content).get("days")
        if not isinstance(days, int):
            return VerificationResult(Verdict.UNKNOWN)
        if days > self.allowed_days:
            detail = f"{days} > {self.allowed_days}"
            return VerificationResult(Verdict.FAIL, (Diagnostic("too_long", "days", detail),))
        return VerificationResult(Verdict.PASS)


async def main() -> None:
    gate = OutputGate(verifiers=[RefundWindow(allowed_days=30)])
    try:
        for candidate in ({"days": 30}, {"days": 90}, {"text": "soon"}):
            result = await gate.acheck(candidate)
            codes = [diagnostic.code for diagnostic in result.diagnostics]
            print(result.decision, result.reason, codes)
    finally:
        await gate.runtime.aclose()


if __name__ == "__main__":
    asyncio.run(main())
