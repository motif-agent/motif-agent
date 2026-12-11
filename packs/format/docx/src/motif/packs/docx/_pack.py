"""The docx pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.docx import _tools

pack = Pack("docx", group="format", license="Apache-2.0")
pack.tool(name="text.extract")(_tools.extract_text)
pack.tool(name="table.extract")(_tools.extract_tables)
pack.tool(name="body.extract")(_tools.extract_body)
