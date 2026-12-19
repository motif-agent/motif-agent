from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.common import EVIDENCE_MISSING, part_of, string_tuple
from tystio.agent.blocks.reconcile.service import Number, keys_of, reconciled, tolerances_of
from tystio.agent.kernel.values import json_value
from tystio.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult

MODULE = "blocks/reconcile/verifiers.py"

EVIDENCE_NOT_RECORDS = "evidence_not_records"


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
        self._key = keys_of(MODULE, key)
        self._fields = None if fields is None else string_tuple(MODULE, "fields", fields)
        self._tolerances = tolerances_of(MODULE, tolerance)
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        if len(evidence) != 2:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_MISSING),))
        left, right = (snapshot.value for snapshot in evidence)
        if not self._record_lists(left, right):
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_NOT_RECORDS),))
        try:
            expected = json_value(
                reconciled(left, right, self._key, self._fields, tolerances=self._tolerances)
            )
        except (ValueError, TypeError):
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_NOT_RECORDS),))
        claimed = part_of(subject.value, self._field)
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
