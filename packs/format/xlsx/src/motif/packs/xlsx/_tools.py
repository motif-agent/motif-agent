import asyncio
from typing import Any

from motif.agent.core.values import json_value
from motif.packs.xlsx import sheet, table
from motif.packs.xlsx._shared.archive import decoded

MODULE = "packs/xlsx/_tools.py"


def _sheets(data_base64: str) -> list[Any]:
    return [json_value(found) for found in sheet.extract(decoded(MODULE, data_base64))]


def _tables(data_base64: str) -> list[Any]:
    return [json_value(found) for found in table.extract(decoded(MODULE, data_base64))]


async def extract_sheets(data_base64: str) -> list[Any]:
    """Give the sheets of a base64-encoded XLSX workbook in order.

    Each sheet has ``name``, ``visible``, ``merged`` (ranges such as ``"A1:B2"``) and ``cells``:
    ``reference`` (``"B3"``), 1-based ``row`` and ``column``, ``value`` and ``formula`` (null).
    Numbers are decimal strings, dates and times ISO 8601 strings, booleans true or false, text
    strings, and formula errors ``{"code": "#DIV/0!"}``; a formula gives its last saved value.
    """
    return await asyncio.to_thread(_sheets, data_base64)


async def extract_tables(data_base64: str) -> list[Any]:
    """Give each sheet of a base64-encoded XLSX workbook as rows of values.

    Each table has ``sheet``, ``origin`` (the cell at the top-left, such as ``"B2"``) and
    ``rows``. Values are written as in ``sheet.extract``; empty cells, and the cells a merged
    range covers apart from its top-left one, are null.
    """
    return await asyncio.to_thread(_tables, data_base64)
