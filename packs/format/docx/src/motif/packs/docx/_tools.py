import asyncio
from typing import Any

from motif.agent.core.values import json_value
from motif.packs.docx import body, table, text
from motif.packs.docx._shared.archive import decoded

MODULE = "packs/docx/_tools.py"


def _text(data_base64: str) -> str:
    return text.extract(decoded(MODULE, data_base64))


def _tables(data_base64: str) -> list[list[list[str]]]:
    return [[list(row) for row in grid] for grid in table.extract(decoded(MODULE, data_base64))]


def _body(data_base64: str) -> list[Any]:
    return [json_value(block) for block in body.extract(decoded(MODULE, data_base64))]


async def extract_text(data_base64: str) -> str:
    """Give the plain text of a base64-encoded DOCX document, one line per paragraph."""
    return await asyncio.to_thread(_text, data_base64)


async def extract_tables(data_base64: str) -> list[list[list[str]]]:
    """Give the tables of a base64-encoded DOCX document as rows of cell strings."""
    return await asyncio.to_thread(_tables, data_base64)


async def extract_body(data_base64: str) -> list[Any]:
    """Give the body of a base64-encoded DOCX document in reading order.

    A paragraph is ``{"text", "style", "heading", "item"}``: ``style`` is the style name or
    null, ``heading`` the outline level 1 to 9 or null, and ``item`` null or
    ``{"level": 1.., "ordered": bool}`` for a list item. A table is a list of rows of strings.
    """
    return await asyncio.to_thread(_body, data_base64)
