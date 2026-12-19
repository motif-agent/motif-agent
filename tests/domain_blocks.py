import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from locale_fakes import PHONE_PATTERNS, WIDTH_STEPS
from tystio.agent.blocks import pii
from tystio.agent.blocks.classify import Classification, Label, classify
from tystio.agent.blocks.guardrail import (
    Ask,
    GuardrailCheck,
    GuardrailDecision,
    GuardrailFinding,
    Stage,
)
from tystio.agent.blocks.normalize import normalize
from tystio.agent.blocks.pii import Masked
from tystio.agent.blocks.repository.model import ModelProvider
from tystio.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from tystio.agent.blocks.route import RouteRule, RoutingResult, route
from tystio.agent.sdk import (
    Context,
    Diagnostic,
    Snapshot,
    Verdict,
    VerificationCalls,
    VerificationResult,
    block,
)

WORD = re.compile(r"\w+")
ORDER_PATTERNS = {**PHONE_PATTERNS, "order_id": (r"\bORD-\d{6}\b",)}
SUPPORT_LABELS = (Label("refund", "money back"), Label("delivery", "where is my parcel"))
SUPPORT_RULES = {"refund": (r"환불", r"refund"), "delivery": (r"배송", r"택배")}
SUPPORT_ROUTES = {"refund": "billing_desk", "delivery": "logistics_desk"}


def strip_emoji(text: str) -> str:
    return "".join(character for character in text if ord(character) < 0x1F000)


SUPPORT_STEPS = (*WIDTH_STEPS, strip_emoji)


def keyword_search(name: str, documents: Sequence[Document]) -> SearchProvider:
    def words(text: str) -> set[str]:
        return {word.casefold() for word in WORD.findall(text)}

    async def search(request: SearchRequest) -> Mapping[str, Any]:
        asked = words(request.query)
        scored = [
            (len(asked & words(document.text)) / max(len(asked), 1), document)
            for document in documents
        ]
        ranked = sorted(
            (pair for pair in scored if pair[0] > 0), key=lambda pair: pair[0], reverse=True
        )
        return {
            "documents": [
                {
                    "id": document.id,
                    "text": document.text,
                    "score": score,
                    "metadata": dict(document.metadata),
                }
                for score, document in ranked[: request.limit]
            ]
        }

    return SearchProvider(name, search)


def order_number_check(check_id: str = "order-number-leak") -> GuardrailCheck:
    async def check(subject: Any, stage: Stage, ask: Ask) -> GuardrailFinding | None:
        if re.search(r"ORD-\d{6}", json.dumps(subject, ensure_ascii=False)):
            return GuardrailFinding(check_id, "order_number_exposed", GuardrailDecision.REVISE)
        return None

    return check


@dataclass(frozen=True)
class Triage:
    masked: Masked
    classification: Classification
    routing: RoutingResult


def urgent(classification: Classification) -> bool:
    return classification.label == "refund" and classification.decided_by == "model"


@block(role="triage", description="Normalize, mask, classify and route a support message")
async def triage(
    ctx: Context,
    message: str,
    *,
    model: ModelProvider | None = None,
    minimum_confidence: float = 0.6,
) -> Triage:
    cleaned = await normalize(ctx, message, steps=SUPPORT_STEPS)
    masked = await pii.mask(ctx, cleaned, patterns=ORDER_PATTERNS)
    classification = await classify(
        ctx, masked.text, SUPPORT_LABELS, rules=SUPPORT_RULES, model=model
    )
    routing = await route(
        ctx,
        classification,
        SUPPORT_ROUTES,
        fallback="human_agent",
        rules=[RouteRule("urgent-refund", "priority_desk", urgent)],
        minimum_confidence=minimum_confidence,
    )
    return Triage(masked, classification, routing)


class ChunkProvenanceVerifier:
    verifier_version = "1"

    def __init__(self, dimension_id: str, *, verifier_id: str = "chunk-provenance") -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        sources = [json.loads(snapshot.content) for snapshot in evidence]
        if len(sources) != 1 or not isinstance(sources[0], str):
            return VerificationResult(Verdict.UNKNOWN, (Diagnostic("source_missing"),))
        source = sources[0]
        chunks = json.loads(subject.content)
        broken = [
            Diagnostic("chunk_not_in_source", str(chunk.get("id")))
            for chunk in chunks
            if source[chunk["metadata"]["start"] : chunk["metadata"]["end"]] != chunk["text"]
        ]
        return VerificationResult(Verdict.FAIL if broken else Verdict.PASS, tuple(broken))


DOMAIN_BLOCKS = (triage,)
