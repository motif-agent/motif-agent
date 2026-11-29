import json
from collections.abc import Sequence
from datetime import date

from motif.agent.blocks.common import part_of
from motif.agent.blocks.resolve_date.service import iso_date
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


class DateVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str = "date",
        earliest: date | None = None,
        latest: date | None = None,
        verifier_id: str = "date",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field
        self._earliest = earliest
        self._latest = latest

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        claimed = iso_date(part_of(json.loads(subject.content), self._field))
        if claimed is None:
            return VerificationResult(Verdict.FAIL, (Diagnostic("date_invalid", self._field),))
        if not self._within_range(claimed):
            return VerificationResult(Verdict.FAIL, (Diagnostic("date_out_of_range", self._field),))
        return VerificationResult(Verdict.PASS)

    def _within_range(self, claimed: date) -> bool:
        not_too_early = self._earliest is None or claimed >= self._earliest
        not_too_late = self._latest is None or claimed <= self._latest
        return not_too_early and not_too_late
