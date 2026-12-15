"""Office Open XML spreadsheets: sheets, tables, and ``XlsxParser`` for ``document.parse``."""

from motif.agent.app.pack import Pack
from motif.packs.xlsx import _tools, sheet, table
from motif.packs.xlsx.parser import XlsxParser

pack = Pack("xlsx", group="format", license="Apache-2.0")
pack.tool(name="sheet.extract", key_scope="call")(_tools.extract_sheets)
pack.tool(name="table.extract", key_scope="call")(_tools.extract_tables)

__all__ = ["XlsxParser", "pack", "sheet", "table"]
