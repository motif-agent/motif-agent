from motif.agent.blocks.document.provider import (
    ParserProvider,
    document_payload,
    read_document,
)
from motif.agent.blocks.document.service import (
    MAX_PAGES,
    MEDIA_TYPES,
    PARSE_PROMPT,
    ParsedDocument,
    ParseResponseInvalid,
    parsed_document,
    valid_source,
)
from motif.agent.blocks.repository.model import (
    PARSE_TASK,
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
    require_attempts,
)
from motif.agent.sdk import Context, block

MODULE = "blocks/document/block.py"

PAGE_SCHEMA = object_schema(
    {"number": {"type": "integer", "minimum": 1}, "text": {"type": "string"}}, ["number", "text"]
)
PAGES_SCHEMA = object_schema(
    {"pages": {"type": "array", "items": PAGE_SCHEMA, "minItems": 1, "maxItems": MAX_PAGES}},
    ["pages"],
)


def accepted_media_types(provider: object) -> frozenset[str]:
    if isinstance(provider, ModelProvider):
        return MEDIA_TYPES
    if not isinstance(provider, ParserProvider):
        raise ValueError(
            f"{MODULE}: provider: must be a ModelProvider or a ParserProvider, "
            f"not {type(provider).__name__}"
        )
    media_types = provider.media_types
    if not isinstance(media_types, frozenset) or not all(
        isinstance(media_type, str) for media_type in media_types
    ):
        raise ValueError(
            f"{MODULE}: provider: media_types must be a frozenset of media type strings"
        )
    return media_types


@block(role="document.parse", description="Extract page text from documents a provider reads")
async def parse(
    ctx: Context,
    source: bytes,
    *,
    provider: ModelProvider | ParserProvider,
    media_type: str = "application/pdf",
    prompt: str | None = None,
    attempts: int = 1,
) -> ParsedDocument:
    """A model reads PDF, PNG and JPEG; a parser provider reads its own ``media_types``."""
    valid_source(source, media_type, accepted_media_types(provider))
    require_attempts(attempts, MODULE)
    if isinstance(provider, ModelProvider):
        request = ModelRequest(
            prompt or PARSE_PROMPT,
            document_payload(source, media_type),
            {"task": PARSE_TASK, "maximum_pages": MAX_PAGES},
            PAGES_SCHEMA,
        )
        return await read_within_attempts(
            ctx,
            provider,
            request,
            lambda response: parsed_document(source, response),
            rejections=(ParseResponseInvalid,),
            attempts=attempts,
        )
    response = await read_document(ctx, provider, source, media_type)
    return parsed_document(source, response)
