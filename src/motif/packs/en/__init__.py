"""The English language pack.

``from motif.packs.en import number; number.parse("three hundred fifty million")``. Agents get
``en.number.parse``, ``en.number.extract``, ``en.period.parse`` and ``en.quantity.parse`` once
an app includes ``pack``. ``date.resolve`` reads dates for the standard ``date.resolve``
block: ``Runtime.development(profile=en.profile)``.
"""

from motif.agent.app.pack import Pack
from motif.agent.blocks import date as dates
from motif.agent.sdk.profile import Profile
from motif.packs.en import _tools, date, number, period, quantity

pack = Pack("en", group="language", languages=["en"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)

# English date rules for the standard ``date.resolve`` block, for a whole runtime.
profile = Profile("en", {dates.rules: date.resolve})

__all__ = ["date", "number", "pack", "period", "profile", "quantity"]
