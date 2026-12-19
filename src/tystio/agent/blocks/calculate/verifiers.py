from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from tystio.agent.blocks.calculate.service import CalculationInvalid, evaluate
from tystio.agent.blocks.common import exact_number, part_of
from tystio.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult

MISMATCH = "result_mismatch"
INVALID = "calculation_invalid"


def claimed_result(calculation: Any) -> Decimal | None:
    if not isinstance(calculation, dict):
        return None
    return exact_number(calculation.get("result"))


def recalculated(calculation: dict[str, Any]) -> Decimal | None:
    variables = calculation.get("variables", {})
    expression = calculation.get("expression")
    if not isinstance(variables, dict) or not isinstance(expression, str):
        return None
    try:
        return evaluate(expression, variables)
    except CalculationInvalid:
        return None


def finding(calculation: Any) -> str | None:
    claimed = claimed_result(calculation)
    if claimed is None:
        return INVALID
    actual = recalculated(calculation)
    if actual is None:
        return INVALID
    return None if actual == claimed else MISMATCH


class CalculationVerifier:
    verifier_version = "2"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str = "calculation",
        verifier_id: str = "calculation",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        findings = [finding(claim) for claim in self._claims_in(subject.value)]
        if not findings or INVALID in findings:
            return VerificationResult(Verdict.FAIL, (Diagnostic(INVALID, self._field),))
        if MISMATCH in findings:
            return VerificationResult(Verdict.FAIL, (Diagnostic(MISMATCH, self._field),))
        return VerificationResult(Verdict.PASS)

    def _claims_in(self, value: Any) -> list[Any]:
        value = part_of(value, self._field)
        return value if isinstance(value, list) else [value]
