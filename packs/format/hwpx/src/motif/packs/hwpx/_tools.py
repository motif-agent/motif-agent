import asyncio

from motif.packs.hwpx import table, text
from motif.packs.hwpx._shared.archive import decoded

MODULE = "packs/hwpx/_tools.py"


def _decoded(data_base64: str) -> bytes:
    return decoded(MODULE, data_base64)


def _text(data_base64: str) -> str:
    return text.extract(_decoded(data_base64))


def _tables(data_base64: str) -> list[list[list[str]]]:
    return [[list(row) for row in grid] for grid in table.extract(_decoded(data_base64))]


async def extract_text(data_base64: str) -> str:
    """Give the plain text of a base64-encoded HWPX document, one line per paragraph."""
    return await asyncio.to_thread(_text, data_base64)


async def extract_tables(data_base64: str) -> list[list[list[str]]]:
    """Give the tables of a base64-encoded HWPX document as rows of cell strings."""
    return await asyncio.to_thread(_tables, data_base64)
