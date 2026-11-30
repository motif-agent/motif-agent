import json
from collections.abc import Sequence
from typing import Any

from motif.agent.blocks.common import part_of
from motif.agent.blocks.structured_output.service import (
    PARSE_REJECTIONS,
    Parse,
    parse_and_schema,
)
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


class SchemaVerifier[T]:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        parse: Parse[T] | type[T],
        *,
        field: str | None = None,
        verifier_id: str = "schema",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._parse = parse_and_schema(parse, None)[0]
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        if self._parses(part_of(json.loads(subject.content), self._field)):
            return VerificationResult(Verdict.PASS)
        mismatch = Diagnostic("schema_mismatch", self._field or "")
        return VerificationResult(Verdict.FAIL, (mismatch,))

    def _parses(self, value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        try:
            self._parse(value)
        except PARSE_REJECTIONS:
            return False
        return True
