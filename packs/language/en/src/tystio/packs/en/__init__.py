"""The English language pack."""

from tystio.agent.app.pack import Pack
from tystio.agent.blocks import date as dates
from tystio.agent.sdk.profile import Profile
from tystio.packs.en import _tools, date, number, period, quantity

pack = Pack("en", group="language", languages=["en"], license="Apache-2.0")
pack.tool(name="number.parse", key_scope="call")(_tools.parse_number)
pack.tool(name="number.extract", key_scope="call")(_tools.extract_numbers)
pack.tool(name="period.parse", key_scope="call")(_tools.parse_period)
pack.tool(name="quantity.parse", key_scope="call")(_tools.parse_quantity)

profile = Profile("en", {dates.rules: date.resolve})

__all__ = ["date", "number", "pack", "period", "profile", "quantity"]
