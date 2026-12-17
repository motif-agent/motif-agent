from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from motif.agent.blocks.common import fields_missing, missing_fields, part_of
from motif.agent.blocks.guardrail.service import (
    STAGES,
    GuardrailCheck,
    GuardrailDecision,
    GuardrailInvalid,
    Stage,
    checked,
)
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    model_response,
    request_payload,
)
from motif.agent.sdk import (
    MODEL_ACTION,
    Diagnostic,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
)

MODULE = "blocks/guardrail/verifiers.py"

VERDICT_OF = MappingProxyType(
    {
        GuardrailDecision.ALLOW: Verdict.PASS,
        GuardrailDecision.REVISE: Verdict.FAIL,
        GuardrailDecision.REVIEW: Verdict.UNKNOWN,
        GuardrailDecision.BLOCK: Verdict.FAIL,
    }
)


class GuardrailVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        checks: Sequence[GuardrailCheck],
        *,
        stage: Stage = "output",
        field: str | None = None,
        verifier_id: str = "guardrail",
    ) -> None:
        if not checks or not all(callable(check) for check in checks):
            raise ValueError(f"{MODULE}: checks: must hold at least one callable check")
        if stage not in STAGES:
            raise ValueError(f"{MODULE}: stage: is not a guardrail stage")
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._checks = tuple(checks)
        self._stage: Stage = stage
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        async def ask(judge: ModelProvider, request: ModelRequest) -> Mapping[str, Any]:
            return model_response(
                await calls.invoke(judge.name, MODEL_ACTION, request_payload(request))
            )

        absent = missing_fields(subject.value, [self._field] if self._field else None)
        if absent:
            return fields_missing(absent)
        checked_value = part_of(subject.value, self._field)
        try:
            result = await checked(checked_value, self._stage, self._checks, ask)
        except (GuardrailInvalid, ModelResponseInvalid):
            return VerificationResult(Verdict.UNKNOWN)
        diagnostics = tuple(
            Diagnostic(finding.reason_code, finding.check_id) for finding in result.findings
        )
        blocked = result.decision is GuardrailDecision.BLOCK
        return VerificationResult(VERDICT_OF[result.decision], diagnostics, revisable=not blocked)
