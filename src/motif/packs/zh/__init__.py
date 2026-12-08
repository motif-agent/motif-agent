"""The Chinese language pack.

``from motif.packs.zh import number; number.parse("三亿五千万")``. Agents get
``zh.number.parse``, ``zh.number.extract``, ``zh.period.parse`` and ``zh.quantity.parse`` once
an app includes ``pack``. ``date.resolve`` reads dates for the standard ``date.resolve``
block: ``Runtime.development(profile=zh.profile)``. Simplified and traditional characters are
both read.
"""

from motif.agent.app.pack import Pack
from motif.agent.blocks import date as dates
from motif.agent.sdk.profile import Profile
from motif.packs.zh import _tools, date, number, period, quantity

pack = Pack("zh", group="language", languages=["zh"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)

# Chinese date rules for the standard ``date.resolve`` block, for a whole runtime.
profile = Profile("zh", {dates.rules: date.resolve})

__all__ = ["date", "number", "pack", "period", "profile", "quantity"]
