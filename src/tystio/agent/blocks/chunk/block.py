from tystio.agent.blocks.chunk.service import chunks_of, require_sizes
from tystio.agent.blocks.document.service import ParsedDocument
from tystio.agent.blocks.repository.search import Document
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.sdk import Context, block

MODULE = "blocks/chunk/block.py"


def document_identity(
    document: str | Document | ParsedDocument,
    document_id: str | None,
    *,
    module: str = MODULE,
    plain_text_id: str | None = None,
) -> str:
    """The given id, else the id a Document or ParsedDocument carries, else plain_text_id."""
    if document_id is not None:
        return require_nonempty_text(module, "document_id", document_id)
    if isinstance(document, Document):
        return document.id
    if isinstance(document, ParsedDocument):
        return document.source_digest
    if isinstance(document, str) and plain_text_id is not None:
        return plain_text_id
    if isinstance(document, str):
        raise ValueError(f"{module}: document_id: plain text needs a document_id")
    raise ValueError(f"{module}: document: must be text, a Document or a ParsedDocument")


@block(role="chunk", description="Split a document into overlapping chunks that keep their source")
async def chunk(
    ctx: Context,
    document: str | Document | ParsedDocument,
    *,
    size: int = 1000,
    overlap: int = 100,
    document_id: str | None = None,
) -> tuple[Document, ...]:
    identity = document_identity(document, document_id)
    require_sizes(size, overlap)
    return chunks_of(document, identity, size, overlap)
