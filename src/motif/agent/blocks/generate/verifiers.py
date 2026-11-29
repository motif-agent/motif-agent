import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.common import part_of
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, request_payload
from motif.agent.sdk import (
    MODEL_ACTION,
    Diagnostic,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
)

GROUNDED_FIELD = "grounded"
MINIMUM_QUOTE_WORD_CHARACTERS = 6
WORD_CHARACTER = re.compile(r"\w")


def is_substantial(quote: str) -> bool:
    return len(WORD_CHARACTER.findall(quote)) >= MINIMUM_QUOTE_WORD_CHARACTERS


class CitationVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        documents: Mapping[str, str],
        *,
        field: str = "claims",
        verifier_id: str = "citation",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._documents = dict(documents)
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        claims = part_of(json.loads(subject.content), self._field)
        if not isinstance(claims, list) or not claims:
            return VerificationResult(Verdict.FAIL, (Diagnostic("claims_missing", self._field),))
        diagnostics = [
            diagnostic
            for number, claim in enumerate(claims, start=1)
            for diagnostic in self._diagnose(f"claim {number}", claim)
        ]
        return VerificationResult(Verdict.FAIL if diagnostics else Verdict.PASS, tuple(diagnostics))

    def _diagnose(self, target: str, claim: Any) -> list[Diagnostic]:
        citations = claim.get("citations") if isinstance(claim, dict) else None
        if not isinstance(citations, list) or not citations:
            return [Diagnostic("citation_missing", target)]
        found: list[Diagnostic] = []
        for citation in citations:
            cited = citation if isinstance(citation, dict) else {}
            evidence_id = str(cited.get("evidence_id"))
            quote = cited.get("quote")
            quote = quote.strip() if isinstance(quote, str) else ""
            if evidence_id not in self._documents:
                found.append(Diagnostic("evidence_not_found", target, f"evidence {evidence_id}"))
            elif not is_substantial(quote):
                found.append(Diagnostic("quote_too_short", target, f"evidence {evidence_id}"))
            elif quote not in self._documents[evidence_id]:
                found.append(Diagnostic("quote_mismatch", target, f"evidence {evidence_id}"))
        return found


class GroundingVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        judge: ModelProvider,
        prompt: str,
        *,
        field: str | None = None,
        verifier_id: str = "grounding",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._judge = judge
        self._prompt = prompt
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        if not evidence:
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic("evidence_missing"),))
        judged = {
            "subject": part_of(json.loads(subject.content), self._field),
            "evidence": [json.loads(snapshot.content) for snapshot in evidence],
        }
        payload = request_payload(ModelRequest(self._prompt, judged))
        judgement = await calls.invoke(self._judge.name, MODEL_ACTION, payload)
        grounded = judgement.get(GROUNDED_FIELD) if isinstance(judgement, dict) else None
        if not isinstance(grounded, bool):
            return VerificationResult(Verdict.UNKNOWN)
        if not grounded:
            return VerificationResult(
                Verdict.FAIL, (Diagnostic("not_grounded", self._field or ""),)
            )
        return VerificationResult(Verdict.PASS)
