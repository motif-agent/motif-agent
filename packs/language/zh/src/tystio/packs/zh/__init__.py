"""The Chinese language pack (simplified and traditional)."""

from tystio.agent.app.pack import Pack
from tystio.agent.blocks import date as dates
from tystio.agent.sdk.profile import Profile
from tystio.packs.zh import _tools, date, number, period, quantity

pack = Pack("zh", group="language", languages=["zh"], license="Apache-2.0")
pack.tool(name="number.parse", key_scope="call")(_tools.parse_number)
pack.tool(name="number.extract", key_scope="call")(_tools.extract_numbers)
pack.tool(name="period.parse", key_scope="call")(_tools.parse_period)
pack.tool(name="quantity.parse", key_scope="call")(_tools.parse_quantity)

profile = Profile("zh", {dates.rules: date.resolve})

__all__ = ["date", "number", "pack", "period", "profile", "quantity"]
