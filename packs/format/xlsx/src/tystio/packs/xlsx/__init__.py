"""Office Open XML spreadsheets: sheets, tables, and ``XlsxParser`` for ``document.parse``."""

from tystio.agent.app.pack import Pack
from tystio.packs.xlsx import _tools, sheet, table
from tystio.packs.xlsx.parser import XlsxParser

pack = Pack("xlsx", group="format", license="Apache-2.0")
pack.tool(name="sheet.extract", key_scope="call")(_tools.extract_sheets)
pack.tool(name="table.extract", key_scope="call")(_tools.extract_tables)

__all__ = ["XlsxParser", "pack", "sheet", "table"]
