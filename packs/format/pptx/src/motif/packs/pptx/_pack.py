"""The pptx pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.pptx import _tools

pack = Pack("pptx", group="format", license="Apache-2.0")
pack.tool(name="text.extract")(_tools.extract_text)
pack.tool(name="table.extract")(_tools.extract_tables)
pack.tool(name="slide.extract")(_tools.extract_slides)
