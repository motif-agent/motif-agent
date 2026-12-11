"""The xlsx pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.xlsx import _tools

pack = Pack("xlsx", group="format", license="Apache-2.0")
pack.tool(name="sheet.extract")(_tools.extract_sheets)
pack.tool(name="table.extract")(_tools.extract_tables)
