"""Office Open XML presentations: slides, text, tables, and ``PptxParser`` for documents."""

from motif.agent.app.pack import Pack
from motif.packs.pptx import _tools, slide, table, text
from motif.packs.pptx.parser import PptxParser

pack = Pack("pptx", group="format", license="Apache-2.0")
pack.tool(name="text.extract", key_scope="call")(_tools.extract_text)
pack.tool(name="table.extract", key_scope="call")(_tools.extract_tables)
pack.tool(name="slide.extract", key_scope="call")(_tools.extract_slides)

__all__ = ["PptxParser", "pack", "slide", "table", "text"]
