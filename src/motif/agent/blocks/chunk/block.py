from motif.agent.blocks.chunk.service import chunks_of, require_sizes
from motif.agent.blocks.parse_document.service import ParsedDocument
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context, block


def identity_of(document: str | Document | ParsedDocument, document_id: str | None) -> str:
    if document_id is not None:
        if not isinstance(document_id, str) or not document_id:
            raise ValueError("blocks/chunk/block.py: document_id: must be a non-empty string")
        return document_id
    if isinstance(document, Document):
        return document.id
    if isinstance(document, ParsedDocument):
        return document.source_digest
    if isinstance(document, str):
        raise ValueError("blocks/chunk/block.py: document_id: plain text needs a document_id")
    raise ValueError(
        "blocks/chunk/block.py: document: must be text, a Document or a ParsedDocument"
    )


@block(role="chunk", description="Split a document into overlapping chunks that keep their source")
async def chunk(
    ctx: Context,
    document: str | Document | ParsedDocument,
    *,
    size: int = 1000,
    overlap: int = 100,
    document_id: str | None = None,
) -> tuple[Document, ...]:
    identity = identity_of(document, document_id)
    require_sizes(size, overlap)
    return chunks_of(document, identity, size, overlap)
