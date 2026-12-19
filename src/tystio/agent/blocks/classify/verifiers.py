from collections.abc import Iterable, Sequence
from typing import Any

from tystio.agent.blocks.common import part_of, string_tuple
from tystio.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult

MODULE = "blocks/classify/verifiers.py"


class AllowedLabelVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        labels: Iterable[str],
        *,
        field: str = "label",
        verifier_id: str = "allowed-label",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._allowed = frozenset(string_tuple(MODULE, "labels", labels))
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        labels = self._labels_in(subject.value)
        if not labels:
            return VerificationResult(Verdict.FAIL, (Diagnostic("label_missing", self._field),))
        if not set(labels) <= self._allowed:
            return VerificationResult(Verdict.FAIL, (Diagnostic("label_not_allowed", self._field),))
        return VerificationResult(Verdict.PASS)

    def _labels_in(self, value: Any) -> list[str]:
        value = part_of(value, self._field)
        found = value if isinstance(value, list) else [value]
        return found if all(isinstance(label, str) for label in found) else []
