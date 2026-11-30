from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.citations import comparable_text
from motif.agent.blocks.common import comparable
from motif.agent.blocks.extract import EntityType, Extraction, extract
from motif.agent.blocks.extract.block import types_of
from motif.agent.blocks.extract.service import FoundBy
from motif.agent.blocks.parse_document import ParsedDocument
from motif.agent.blocks.repository.model import ModelProvider
from motif.agent.blocks.repository.search import Document
from motif.agent.blocks.values import json_value
from motif.agent.sdk import Context, block

__all__ = ["DocumentFields", "FieldValue", "extract_document"]

MODULE = "recipes/document_extraction.py"
DEFAULT_DOCUMENT_ID = "document"


@dataclass(frozen=True)
class FieldValue:
    field: str
    text: str
    evidence_id: str
    start: int
    end: int
    found_by: FoundBy
    confidence: float | None = None


@dataclass(frozen=True)
class DocumentFields:
    values: Mapping[str, tuple[str, ...]]
    found: tuple[FieldValue, ...]
    missing: tuple[str, ...]
    conflicting: tuple[str, ...]
    sources: tuple[Document, ...]

    @property
    def complete(self) -> bool:
        return not self.missing and not self.conflicting

    def text_of(self, field: str) -> str | None:
        if field not in self.values:
            raise KeyError(f"{MODULE}: text_of: '{field}' is not one of the fields")
        texts = self.values[field]
        return texts[0] if len(texts) == 1 else None

    @property
    def value(self) -> Any:
        return {
            "values": {field: list(texts) for field, texts in self.values.items()},
            "entities": json_value(self.found),
            "missing": list(self.missing),
            "conflicting": list(self.conflicting),
        }

    @property
    def evidence(self) -> tuple[Any, ...]:
        return ({source.id: source.text for source in self.sources},)


def same_value(text: str) -> str:
    return comparable(comparable_text(text))


def require_consistent_arguments(
    fields: Sequence[EntityType],
    model: ModelProvider | None,
    required: Sequence[str],
    multiple: Sequence[str],
    concurrency: int,
) -> None:
    names = [field.name for field in fields]
    if not names or len(set(names)) != len(names):
        raise ValueError(f"{MODULE}: fields: give at least one field and unique names")
    for target, named in (("required", required), ("multiple", multiple)):
        if isinstance(named, str) or not set(named) <= set(names):
            raise ValueError(f"{MODULE}: {target}: must name fields from fields")
    if model is None and not any(field.patterns for field in fields):
        raise ValueError(
            f"{MODULE}: model: give a model, or patterns on the fields, to find values"
        )
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or concurrency < 1:
        raise ValueError(f"{MODULE}: concurrency: must be at least 1")


def sources_of(source: str | Document | ParsedDocument, document_id: str) -> tuple[Document, ...]:
    if isinstance(source, ParsedDocument):
        return tuple(
            Document(f"{document_id}#page-{page.number}", page.text, None, {"page": page.number})
            for page in source.pages
        )
    if isinstance(source, Document):
        return (Document(document_id, source.text, None, source.metadata),)
    return (Document(document_id, source),)


def identity_of(source: str | Document | ParsedDocument, document_id: str | None) -> str:
    if document_id is not None:
        return document_id
    if isinstance(source, Document):
        return source.id
    if isinstance(source, ParsedDocument):
        return source.source_digest
    return DEFAULT_DOCUMENT_ID


def evidence_id_of(piece: Document, document_id: str, paged: bool) -> str:
    return f"{document_id}#page-{piece.metadata['page']}" if paged else document_id


def located(
    pieces: Sequence[Document], found: Sequence[Extraction], document_id: str, paged: bool
) -> tuple[FieldValue, ...]:
    distinct: dict[tuple[str, str, int, int], FieldValue] = {}
    for piece, extraction in zip(pieces, found, strict=True):
        offset = piece.metadata["start"]
        evidence_id = evidence_id_of(piece, document_id, paged)
        for entity in extraction.entities:
            start, end = offset + entity.start, offset + entity.end
            distinct.setdefault(
                (entity.type, evidence_id, start, end),
                FieldValue(
                    entity.type,
                    entity.text,
                    evidence_id,
                    start,
                    end,
                    entity.found_by,
                    entity.confidence,
                ),
            )
    return tuple(distinct.values())


def distinct_texts(found: Sequence[FieldValue], field: str) -> tuple[str, ...]:
    texts: dict[str, str] = {}
    for value in found:
        if value.field == field:
            texts.setdefault(same_value(value.text), value.text)
    return tuple(texts.values())


@block(
    role="document_extraction",
    description="Find field values in a long document and keep where each one was found",
)
async def extract_document(
    ctx: Context,
    source: str | Document | ParsedDocument,
    fields: Sequence[EntityType | str],
    *,
    model: ModelProvider | None = None,
    required: Sequence[str] | None = None,
    multiple: Sequence[str] = (),
    document_id: str | None = None,
    chunk_size: int = 4000,
    overlap: int = 200,
    concurrency: int = 4,
    attempts: int = 2,
) -> DocumentFields:
    types = types_of(fields)
    names = [field.name for field in types]
    wanted = names if required is None else list(required)
    require_consistent_arguments(types, model, wanted, multiple, concurrency)
    identity = identity_of(source, document_id)
    pieces = await chunk(ctx, source, size=chunk_size, overlap=overlap, document_id=identity)
    found = await ctx.parallel(
        *(extract(ctx, piece.text, types, model=model, attempts=attempts) for piece in pieces),
        limit=concurrency,
    )
    paged = isinstance(source, ParsedDocument)
    ordered = sources_of(source, identity)
    rank = {document.id: index for index, document in enumerate(ordered)}
    values = sorted(
        located(pieces, found, identity, paged),
        key=lambda value: (rank[value.evidence_id], value.start, value.end, value.field),
    )
    texts = {name: distinct_texts(values, name) for name in names}
    conflicting = tuple(name for name in names if name not in multiple and len(texts[name]) > 1)
    missing = tuple(name for name in wanted if not texts[name])
    ctx.annotate("fields", "complete" if not missing and not conflicting else "incomplete")
    return DocumentFields(texts, tuple(values), missing, conflicting, ordered)
