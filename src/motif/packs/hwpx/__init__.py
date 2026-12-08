"""The HWPX format pack: Hancom Office documents (OWPML, KS X 6101).

``from motif.packs.hwpx import text, table``: ``text.extract(data)`` gives plain text and
``table.extract(data)`` gives tables as rows of cell strings. ``HwpxParser`` reads HWPX for
the standard ``document.parse`` block, one page per section. Agents get ``hwpx.text.extract``
and ``hwpx.table.extract``, taking the document as base64, once an app includes ``pack``.
Only the Python standard library is used; archives are size-limited and XML with a DOCTYPE is
refused.
"""

from motif.agent.app.pack import Pack
from motif.packs.hwpx import _tools, table, text
from motif.packs.hwpx.parser import HwpxParser

pack = Pack("hwpx", group="format", license="Apache-2.0")
pack.tool(name="text.extract")(_tools.extract_text)
pack.tool(name="table.extract")(_tools.extract_tables)

__all__ = ["HwpxParser", "pack", "table", "text"]
