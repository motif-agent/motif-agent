"""The hwpx pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.hwpx import _tools

pack = Pack("hwpx", group="format", license="Apache-2.0")
pack.tool(name="text.extract")(_tools.extract_text)
pack.tool(name="table.extract")(_tools.extract_tables)
