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


@block(role="parse_document", description="Extract page text from PDF and image documents")
async def parse_document(
    ctx: Context,
    source: bytes,
    *,
    provider: ModelProvider | ParserProvider,
    media_type: str = "application/pdf",
    prompt: str = DEFAULT_PROMPT,
) -> ParsedDocument:
    """Read page text with a model, or with a parser provider for the formats it names.

    A model reads PDF, PNG and JPEG. A parser provider reads its ``media_types``: a format
    pack's provider, such as ``motif.packs.hwpx.HwpxParser``, adds its own formats.
    """
    accepted = MEDIA_TYPES if isinstance(provider, ModelProvider) else provider.media_types
    valid_source(source, media_type, accepted)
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
