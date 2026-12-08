import json
from collections.abc import Sequence
from typing import Self

from motif.agent.blocks.common import missing_fields, selected_strings
from motif.agent.blocks.mask_pii.service import (
    DEFAULT_MASK,
    DEFAULT_PATTERNS,
    Patterns,
    find_pii,
    masked_text,
    require_usable_patterns,
)
from motif.agent.blocks.mask_pii.settings import patterns as patterns_setting
from motif.agent.sdk import (
    Diagnostic,
    Profile,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
)


class PiiVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        patterns: Patterns | None = None,
        fields: Sequence[str] | None = None,
        verifier_id: str = "no-pii",
    ) -> None:
        """``patterns`` left out come from the runtime's profile (``pii.patterns``), as for
        ``pii.mask``, and otherwise are ``DEFAULT_PATTERNS``."""
        if patterns is not None:
            require_usable_patterns(patterns)
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._given = patterns
        self._patterns = DEFAULT_PATTERNS if patterns is None else patterns
        self._fields = None if fields is None else tuple(fields)

    def with_profile(self, profile: Profile) -> Self:
        """This verifier with the profile's patterns, unless patterns were given to it."""
        if self._given is not None or patterns_setting not in profile:
            return self
        return type(self)(
            self.dimension_id,
            patterns=profile.get(patterns_setting),
            fields=self._fields,
            verifier_id=self.verifier_id,
        )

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
