import json
from collections.abc import Sequence
from typing import Any

from motif.agent.blocks.common import part_of
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


def is_position(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_entity(value: Any) -> bool:
    if not isinstance(value, dict) or not isinstance(value.get("text"), str):
        return False
    start, end = value.get("start"), value.get("end")
    return (start is None and end is None) or (is_position(start) and is_position(end))


def lies_in(source: str, entity: dict[str, Any]) -> bool:
    text, start, end = entity["text"], entity.get("start"), entity.get("end")
    if start is None:
        return text in source
    return bool(0 <= start <= end and source[start:end] == text)


class SpanInSourceVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str = "entities",
        source_field: str = "text",
        verifier_id: str = "span-in-source",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field
        self._source_field = source_field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        released = json.loads(subject.content)
        source = part_of(released, self._source_field)
        entities = part_of(released, self._field)
        if (
            not isinstance(source, str)
            or not isinstance(entities, list)
            or not all(is_entity(entity) for entity in entities)
        ):
            return VerificationResult(Verdict.FAIL, (Diagnostic("entities_missing", self._field),))
        if not all(lies_in(source, entity) for entity in entities):
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("span_not_in_source", self._field),)
            )
        return VerificationResult(Verdict.PASS)
