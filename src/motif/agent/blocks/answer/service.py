from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.citations import citation_problem, comparable_documents
from motif.agent.blocks.common import BlockInvalid
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context

MODULE = "blocks/answer/service.py"

TEXT_FIELD = "text"
CLAIMS_FIELD = "claims"
ANSWER_TASK = "answer"
ANSWER_PROMPT = (
    "Answer the question using only the given documents. Return a JSON object with 'text', "
    "the answer or null when the documents do not contain it, and 'claims', a list of objects "
    "with 'text' and 'citations'. Each citation names a document 'evidence_id' and a 'quote' "
    "copied word for word from that document."
)
CITATION_SCHEMA = object_schema(
    {"evidence_id": {"type": "string"}, "quote": {"type": "string", "minLength": 1}},
    ["evidence_id", "quote"],
)
CLAIM_SCHEMA = object_schema(
    {
        "text": {"type": "string", "minLength": 1},
        "citations": {"type": "array", "items": CITATION_SCHEMA, "minItems": 1},
    },
    ["text", "citations"],
)
ANSWER_SCHEMA = object_schema(
    {
        TEXT_FIELD: {"type": ["string", "null"]},
        CLAIMS_FIELD: {"type": "array", "items": CLAIM_SCHEMA},
    },
    [TEXT_FIELD, CLAIMS_FIELD],
)


class AnswerInvalid(BlockInvalid): ...


@dataclass(frozen=True)
class Citation:
    evidence_id: str
    quote: str


@dataclass(frozen=True)
class Claim:
    text: str
    citations: tuple[Citation, ...]


@dataclass(frozen=True)
class Answer:
    text: str | None
    claims: tuple[Claim, ...]

    @property
    def abstained(self) -> bool:
        return self.text is None

    @property
    def cited_ids(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                citation.evidence_id for claim in self.claims for citation in claim.citations
            )
        )


def refused(target: str, reason: str) -> AnswerInvalid:
    return AnswerInvalid(f"{MODULE}: {target}: {reason}")


def non_empty_text(value: Any, target: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise refused(target, "must be a non-empty string")
    return value


def citation_of(value: Any, target: str, documents: Mapping[str, str]) -> Citation:
    if not isinstance(value, dict):
        raise refused(target, "each citation must be an object")
    evidence_id, quote = value.get("evidence_id"), value.get("quote")
    if not isinstance(evidence_id, str) or not isinstance(quote, str):
        raise refused(target, "a citation needs string 'evidence_id' and 'quote'")
    problem = citation_problem(evidence_id, quote, documents)
    if problem is not None:
        raise refused(target, f"{problem} for evidence '{evidence_id}'")
    return Citation(evidence_id, quote)


def claim_of(value: Any, target: str, documents: Mapping[str, str]) -> Claim:
    if not isinstance(value, dict):
        raise refused(target, "each claim must be an object")
    citations = value.get("citations")
    if not isinstance(citations, list) or not citations:
        raise refused(target, "every claim must cite at least one document")
    return Claim(
        non_empty_text(value.get(TEXT_FIELD), target),
        tuple(citation_of(citation, target, documents) for citation in citations),
    )


def answer_of(response: Mapping[str, Any], documents: Mapping[str, str]) -> Answer:
    if TEXT_FIELD not in response:
        raise refused("text", f"response has no '{TEXT_FIELD}' field")
    claims = response.get(CLAIMS_FIELD, [])
    if not isinstance(claims, list):
        raise refused("claims", f"'{CLAIMS_FIELD}' must be a list")
    if response[TEXT_FIELD] is None:
        if claims:
            raise refused("claims", "an abstained answer must not make claims")
        return Answer(None, ())
    text = non_empty_text(response[TEXT_FIELD], "text")
    if not claims:
        raise refused("claims", "an answer must back its text with at least one claim")
    return Answer(
        text,
        tuple(
            claim_of(claim, f"claim {number}", documents)
            for number, claim in enumerate(claims, start=1)
        ),
    )


def answer_request(
    prompt: str, question: str, documents: Sequence[Document], parameters: Mapping[str, Any]
) -> ModelRequest:
    shown = [{"id": document.id, "text": document.text} for document in documents]
    return ModelRequest(
        prompt,
        {"question": question, "documents": shown},
        {**parameters, "task": ANSWER_TASK},
        ANSWER_SCHEMA,
    )


async def answer_by_model(
    ctx: Context,
    model: ModelProvider,
    request: ModelRequest,
    documents: Sequence[Document],
    *,
    attempts: int,
) -> Answer:
    comparable = comparable_documents({document.id: document.text for document in documents})
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: answer_of(response, comparable),
        rejections=(AnswerInvalid,),
        attempts=attempts,
    )
