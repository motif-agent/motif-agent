"""Office Open XML documents: body, text, tables, and ``DocxParser`` for ``document.parse``."""

from tystio.agent.app.pack import Pack
from tystio.packs.docx import _tools, body, table, text
from tystio.packs.docx.parser import DocxParser

pack = Pack("docx", group="format", license="Apache-2.0")
pack.tool(name="text.extract", key_scope="call")(_tools.extract_text)
pack.tool(name="table.extract", key_scope="call")(_tools.extract_tables)
pack.tool(name="body.extract", key_scope="call")(_tools.extract_body)

__all__ = ["DocxParser", "body", "pack", "table", "text"]
