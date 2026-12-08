"""The English language pack.

``from motif.packs.en import number; number.parse("three hundred fifty million")``. Agents get
``en.number.parse``, ``en.number.extract``, ``en.period.parse`` and ``en.quantity.parse`` once
an app includes ``pack``.
"""

from motif.agent.app.pack import Pack
from motif.packs.en import _tools, number, period, quantity

pack = Pack("en", group="language", languages=["en"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)

__all__ = ["number", "pack", "period", "quantity"]
