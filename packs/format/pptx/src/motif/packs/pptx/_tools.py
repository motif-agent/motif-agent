import asyncio
from typing import Any

from motif.agent.core.values import json_value
from motif.packs.pptx import slide, table, text
from motif.packs.pptx._shared.archive import decoded

MODULE = "packs/pptx/_tools.py"


def _text(data_base64: str) -> str:
    return text.extract(decoded(MODULE, data_base64), notes=True)


def _tables(data_base64: str) -> list[list[list[str]]]:
    return [[list(row) for row in grid] for grid in table.extract(decoded(MODULE, data_base64))]


def _slides(data_base64: str) -> list[Any]:
    return [json_value(found) for found in slide.extract(decoded(MODULE, data_base64), notes=True)]


async def extract_text(data_base64: str) -> str:
    """Give the plain text of a base64-encoded PPTX presentation, speaker notes included.

    Slides come in show order: the title, then each text frame and table row, then the notes.
    """
    return await asyncio.to_thread(_text, data_base64)


async def extract_tables(data_base64: str) -> list[list[list[str]]]:
    """Give the tables of a base64-encoded PPTX presentation as rows of cell strings."""
    return await asyncio.to_thread(_tables, data_base64)


async def extract_slides(data_base64: str) -> list[Any]:
    """Give the slides of a base64-encoded PPTX presentation in show order.

    Each slide is ``{"number", "title", "content", "notes", "hidden"}``: ``title`` and ``notes``
    are strings or null, and ``content`` lists text frames (strings) and tables (lists of rows
    of strings) in drawing order.
    """
    return await asyncio.to_thread(_slides, data_base64)
