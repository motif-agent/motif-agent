from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.citations import EvidenceConflict, evidence_documents, evidence_key
from tystio.agent.blocks.common import EVIDENCE_CONFLICT, EVIDENCE_MISSING, part_of
from tystio.agent.kernel.checks import is_count
from tystio.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult

EVIDENCE_ID = "evidence_id"
ENTITIES_MISSING = "entities_missing"
SPAN_NOT_IN_SOURCE = "span_not_in_source"


def is_entity(value: Any) -> bool:
    if not isinstance(value, dict) or not isinstance(value.get("text"), str) or not value["text"]:
        return False
    start, end = value.get("start"), value.get("end")
    return (start is None and end is None) or (is_count(start) and is_count(end))


def lies_in(source: str, entity: dict[str, Any]) -> bool:
    text, start, end = entity["text"], entity.get("start"), entity.get("end")
    if start is None:
        return text in source
    return bool(0 <= start <= end and source[start:end] == text)


def lies_in_evidence(sources: Mapping[str, str], entity: dict[str, Any]) -> bool:
    identifier = evidence_key(entity.get(EVIDENCE_ID))
    source = None if identifier is None else sources.get(identifier)
    return source is not None and lies_in(source, entity)


class SpanInSourceVerifier:
    verifier_version = "2"

    def __init__(
        self,
        dimension_id: str,
        *,
        field: str = "entities",
        source_field: str | None = "text",
        verifier_id: str = "span-in-source",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._field = field
        self._source_field = source_field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        released = subject.value
        entities = part_of(released, self._field)
        if not isinstance(entities, list) or not all(is_entity(entity) for entity in entities):
            return VerificationResult(Verdict.FAIL, (Diagnostic(ENTITIES_MISSING, self._field),))
        if self._source_field is None:
            return self._checked_against_evidence(entities, evidence)
        source = part_of(released, self._source_field)
        if not isinstance(source, str):
            return VerificationResult(Verdict.FAIL, (Diagnostic(ENTITIES_MISSING, self._field),))
        if not all(lies_in(source, entity) for entity in entities):
            return VerificationResult(Verdict.FAIL, (Diagnostic(SPAN_NOT_IN_SOURCE, self._field),))
        return VerificationResult(Verdict.PASS)

    def _checked_against_evidence(
        self, entities: list[dict[str, Any]], evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        try:
            sources = evidence_documents(snapshot.value for snapshot in evidence)
        except EvidenceConflict:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_CONFLICT),))
        if not sources:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_MISSING),))
        misplaced = [
            Diagnostic(SPAN_NOT_IN_SOURCE, f"{self._field}[{index}]")
            for index, entity in enumerate(entities)
            if not lies_in_evidence(sources, entity)
        ]
        return VerificationResult(Verdict.FAIL if misplaced else Verdict.PASS, tuple(misplaced))
