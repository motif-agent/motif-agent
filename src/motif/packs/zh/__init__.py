"""The Chinese language pack.

``from motif.packs.zh import number; number.parse("三亿五千万")``. Agents get
``zh.number.parse``, ``zh.number.extract``, ``zh.period.parse`` and ``zh.quantity.parse`` once
an app includes ``pack``. Simplified and traditional characters are both read.
"""

from motif.agent.app.pack import Pack
from motif.packs.zh import _tools, number, period, quantity

pack = Pack("zh", group="language", languages=["zh"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)

__all__ = ["number", "pack", "period", "quantity"]
