"""Hancom Office HWPX: text, tables, and ``HwpxParser`` for ``document.parse``."""

from motif.agent.app.pack import Pack
from motif.packs.hwpx import _tools, table, text
from motif.packs.hwpx.parser import HwpxParser

pack = Pack("hwpx", group="format", license="Apache-2.0")
pack.tool(name="text.extract", key_scope="call")(_tools.extract_text)
pack.tool(name="table.extract", key_scope="call")(_tools.extract_tables)

__all__ = ["HwpxParser", "pack", "table", "text"]
