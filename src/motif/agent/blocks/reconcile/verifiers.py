import json
from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.common import part_of
from motif.agent.blocks.reconcile.block import keys_of, tolerances_of
from motif.agent.blocks.reconcile.service import Number, reconciled
from motif.agent.blocks.values import json_value
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


class ReconciliationVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        key: str | Sequence[str],
        fields: Sequence[str] | None = None,
        tolerance: Mapping[str, Number] | None = None,
        field: str | None = None,
        verifier_id: str = "reconciliation",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._key = keys_of(key)
        self._fields = None if fields is None else tuple(fields)
        self._tolerances = tolerances_of(tolerance)
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        if len(evidence) != 2:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic("evidence_missing"),))
        left, right = (json.loads(snapshot.content) for snapshot in evidence)
        if not self._record_lists(left, right):
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic("evidence_not_records"),))
        try:
            expected = json_value(
                reconciled(left, right, self._key, self._fields, self._tolerances)
            )
        except ValueError:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic("evidence_not_records"),))
        claimed = part_of(json.loads(subject.content), self._field)
        if claimed != expected:
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("reconciliation_mismatch", self._field or ""),)
            )
        return VerificationResult(Verdict.PASS)

    @staticmethod
    def _record_lists(*sides: Any) -> bool:
        return all(
            isinstance(side, list) and all(isinstance(record, dict) for record in side)
            for side in sides
        )
