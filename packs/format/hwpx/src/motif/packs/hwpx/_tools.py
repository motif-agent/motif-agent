import asyncio
import base64

from motif.packs.hwpx import _archive, table, text

MODULE = "packs/hwpx/_tools.py"
MAX_BASE64 = (_archive.MAX_BYTES + 2) // 3 * 4


def _decoded(data_base64: str) -> bytes:
    if not isinstance(data_base64, str) or len(data_base64) > MAX_BASE64:
        raise ValueError(f"{MODULE}: data_base64: must be base64 text of at most {MAX_BASE64}")
    try:
        return base64.b64decode(data_base64, validate=True)
    except ValueError:
        raise ValueError(f"{MODULE}: data_base64: not valid base64") from None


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
