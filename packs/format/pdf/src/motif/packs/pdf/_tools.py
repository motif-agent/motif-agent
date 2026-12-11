import asyncio
import base64
from typing import Any

from motif.agent.core.values import json_value
from motif.packs.pdf import _reader, form, metadata, outline, text

MODULE = "packs/pdf/_tools.py"
MAX_BASE64 = (_reader.MAX_BYTES + 2) // 3 * 4


def _decoded(data_base64: str) -> bytes:
    if not isinstance(data_base64, str) or len(data_base64) > MAX_BASE64:
        raise ValueError(f"{MODULE}: data_base64: must be base64 text of at most {MAX_BASE64}")
    try:
        return base64.b64decode(data_base64, validate=True)
    except ValueError:
        raise ValueError(f"{MODULE}: data_base64: not valid base64") from None


async def extract_text(
    data_base64: str, *, first_page: int = 1, last_page: int | None = None, layout: bool = False
) -> Any:
    """Give the text of a base64-encoded PDF's pages as [{"number": 1, "text": "..."}, ...].

    Pages run from ``first_page`` to ``last_page`` (1-based, inclusive; omit ``last_page`` for the
    final page). ``layout`` keeps the page's columns with spaces.
    A PDF that needs a password to open is refused.
    """
    found = await asyncio.to_thread(
        lambda: text.extract(_decoded(data_base64), first=first_page, last=last_page, layout=layout)
    )
    return json_value(found)


async def extract_metadata(data_base64: str) -> Any:
    """Give a base64-encoded PDF's title, author, subject, keywords, creator, producer, dates.

    Returns {"title": ..., "created": "2024-01-02T03:04:05+09:00", "pages": 3, "encrypted": false}
    and the other fields; a missing value is null and a date without an offset has none.
    """
    found = await asyncio.to_thread(lambda: metadata.extract(_decoded(data_base64)))
    return json_value(found)


async def extract_form(data_base64: str) -> Any:
    """Give a base64-encoded PDF's form fields as [{"name", "kind", "value"}, ...].

    ``name`` is the full dotted name and ``kind`` one of text, checkbox, radio, choice, signature.
    ``value`` is text, true or false for a checkbox and for whether a signature is present, the
    chosen state for a radio group, a list for a multiple choice, or null when unset.
    """
    found = await asyncio.to_thread(lambda: form.extract(_decoded(data_base64)))
    return json_value(found)


async def extract_outline(data_base64: str) -> Any:
    """Give a base64-encoded PDF's bookmarks as [{"title", "level", "page"}, ...] in order.

    ``level`` starts at 1 for top entries; ``page`` is 1-based or null when it is not a page.
    """
    found = await asyncio.to_thread(lambda: outline.extract(_decoded(data_base64)))
    return json_value(found)
