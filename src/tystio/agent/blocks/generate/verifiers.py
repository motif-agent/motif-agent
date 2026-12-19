from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.citations import (
    EvidenceConflict,
    citation_problem,
    comparable_documents,
    evidence_documents,
    evidence_key,
)
from tystio.agent.blocks.common import (
    EVIDENCE_CONFLICT,
    EVIDENCE_MISSING,
    fields_missing,
    missing_fields,
    part_of,
)
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    judged_flag,
    object_schema,
)
from tystio.agent.sdk import (
    Diagnostic,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
)

GROUNDED_FIELD = "grounded"
GROUNDING_PROMPT = (
    "Decide whether every statement in the subject is supported by the evidence. "
    "Answer grounded true only when nothing in the subject goes beyond the evidence."
)
GROUNDING_SCHEMA = object_schema({GROUNDED_FIELD: {"type": "boolean"}}, [GROUNDED_FIELD])


class CitationVerifier:
    verifier_version = "2"

    def __init__(
        self,
        dimension_id: str,
        documents: Mapping[str, str] | None = None,
        *,
        field: str = "claims",
        verifier_id: str = "citation",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._documents = None if documents is None else dict(documents)
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        claims = part_of(subject.value, self._field)
        if not isinstance(claims, list) or not claims:
            return VerificationResult(Verdict.FAIL, (Diagnostic("claims_missing", self._field),))
        try:
            given = evidence_documents(snapshot.value for snapshot in evidence)
        except EvidenceConflict:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_CONFLICT),))
        if self._documents is None and not given:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_MISSING),))
        documents = comparable_documents({**given, **(self._documents or {})})
        diagnostics = [
            diagnostic
            for number, claim in enumerate(claims, start=1)
            for diagnostic in self._diagnose(f"claim {number}", claim, documents)
        ]
        return VerificationResult(Verdict.FAIL if diagnostics else Verdict.PASS, tuple(diagnostics))

    def _diagnose(self, target: str, claim: Any, documents: Mapping[str, str]) -> list[Diagnostic]:
        citations = claim.get("citations") if isinstance(claim, dict) else None
        if not isinstance(citations, list) or not citations:
            return [Diagnostic("citation_missing", target)]
        found: list[Diagnostic] = []
        for citation in citations:
            cited = citation if isinstance(citation, dict) else {}
            evidence_id = evidence_key(cited.get("evidence_id"))
            quote = cited.get("quote")
            problem = citation_problem(
                evidence_id, quote if isinstance(quote, str) else "", documents
            )
            if problem is not None:
                cited_as = "no evidence id" if evidence_id is None else f"evidence {evidence_id}"
                found.append(Diagnostic(problem, target, cited_as))
        return found


class GroundingVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        judge: ModelProvider,
        *,
        prompt: str | None = None,
        field: str | None = None,
        verifier_id: str = "grounding",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._judge = judge
        self._prompt = prompt or GROUNDING_PROMPT
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        absent = missing_fields(subject.value, [self._field] if self._field else None)
        if absent:
            return fields_missing(absent)
        if not evidence:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic(EVIDENCE_MISSING),))
        judged = {
            "subject": part_of(subject.value, self._field),
            "evidence": [snapshot.value for snapshot in evidence],
        }
        request = ModelRequest(self._prompt, judged, {}, GROUNDING_SCHEMA)
        grounded = await judged_flag(calls, self._judge, request, GROUNDED_FIELD)
        if grounded is None:
            return VerificationResult(Verdict.UNKNOWN)
        if not grounded:
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("not_grounded", self._field or ""),)
            )
        return VerificationResult(Verdict.PASS)
