"""The Japanese language pack."""

from motif.agent.app.pack import Pack
from motif.agent.blocks import date as dates
from motif.agent.blocks import normalize
from motif.agent.sdk.profile import Profile
from motif.packs.ja import _tools, date, number, period, quantity, text

pack = Pack("ja", group="language", languages=["ja"], license="Apache-2.0")
pack.tool(name="number.parse", key_scope="call")(_tools.parse_number)
pack.tool(name="number.extract", key_scope="call")(_tools.extract_numbers)
pack.tool(name="period.parse", key_scope="call")(_tools.parse_period)
pack.tool(name="quantity.parse", key_scope="call")(_tools.parse_quantity)

profile = Profile("ja", {dates.rules: date.resolve, normalize.steps: text.STEPS})

__all__ = ["date", "number", "pack", "period", "profile", "quantity", "text"]
