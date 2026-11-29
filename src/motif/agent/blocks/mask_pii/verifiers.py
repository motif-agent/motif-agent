import json
from collections.abc import Sequence

from motif.agent.blocks.common import missing_fields, selected_strings
from motif.agent.blocks.mask_pii.service import (
    DEFAULT_MASK,
    DEFAULT_PATTERNS,
    Patterns,
    find_pii,
    masked_text,
    require_usable_patterns,
)
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


class PiiVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        patterns: Patterns = DEFAULT_PATTERNS,
        fields: Sequence[str] | None = None,
        verifier_id: str = "no-pii",
    ) -> None:
        require_usable_patterns(patterns)
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._patterns = patterns
        self._fields = None if fields is None else tuple(fields)

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        released = json.loads(subject.content)
        found = dict.fromkeys(
            (self._without_pii(path), finding.kind)
            for path, text in selected_strings(released, self._fields, "")
            for finding in find_pii(text, self._patterns)
        )
        absent = missing_fields(released, self._fields)
        if not found and absent:
            return VerificationResult(
                Verdict.UNKNOWN, tuple(Diagnostic("field_missing", field) for field in absent)
            )
        if not found:
            return VerificationResult(Verdict.PASS)
        return VerificationResult(
            Verdict.FAIL, tuple(Diagnostic("pii_found", path, kind) for path, kind in found)
        )

    def _without_pii(self, path: str) -> str:
        return masked_text(path, find_pii(path, self._patterns), DEFAULT_MASK)
