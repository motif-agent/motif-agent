from motif.agent.blocks.parse_document.provider import (
    ParserProvider,
    document_payload,
    read_document,
)
from motif.agent.blocks.parse_document.service import (
    MAX_PAGES,
    MEDIA_TYPES,
    ParsedDocument,
    parsed_document,
    valid_source,
)
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    call_model,
    object_schema,
)
from motif.agent.sdk import Context, block

DEFAULT_PROMPT = (
    "Extract the document text faithfully. Return a JSON object with 'pages' "
    "containing consecutive 1-based page numbers and text. Do not invent content."
)
PAGE_SCHEMA = object_schema(
    {"number": {"type": "integer", "minimum": 1}, "text": {"type": "string"}}, ["number", "text"]
)
PAGES_SCHEMA = object_schema(
    {"pages": {"type": "array", "items": PAGE_SCHEMA, "minItems": 1, "maxItems": MAX_PAGES}},
    ["pages"],
)


def _accepted(provider: object) -> frozenset[str]:
    if isinstance(provider, ModelProvider):
        return MEDIA_TYPES
    if not isinstance(provider, ParserProvider):
        raise ValueError(
            "blocks/parse_document/block.py: provider: must be a ModelProvider or a "
            f"ParserProvider, not {type(provider).__name__}"
        )
    media_types = provider.media_types
    if not isinstance(media_types, frozenset) or not all(
        isinstance(media_type, str) for media_type in media_types
    ):
        raise ValueError(
            "blocks/parse_document/block.py: provider: media_types must be a frozenset of "
            "media type strings"
        )
    return media_types


@block(role="parse_document", description="Extract page text from documents a provider reads")
async def parse_document(
    ctx: Context,
    source: bytes,
    *,
    provider: ModelProvider | ParserProvider,
    media_type: str = "application/pdf",
    prompt: str = DEFAULT_PROMPT,
) -> ParsedDocument:
    """A model reads PDF, PNG and JPEG; a parser provider reads its own ``media_types``."""
    valid_source(source, media_type, _accepted(provider))
    if isinstance(provider, ModelProvider):
        response = await call_model(
            ctx,
            provider,
            ModelRequest(
                prompt,
                document_payload(source, media_type),
                {"task": "parse_document", "maximum_pages": MAX_PAGES},
                PAGES_SCHEMA,
            ),
        )
    else:
        response = await read_document(ctx, provider, source, media_type)
    return parsed_document(source, response)
