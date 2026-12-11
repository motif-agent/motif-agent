"""The Chinese language pack (simplified and traditional)."""

from motif.agent.packkit import Pack, Profile, date_rules
from motif.packs.zh import _tools, date, number, period, quantity

pack = Pack("zh", group="language", languages=["zh"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)

profile = Profile("zh", {date_rules: date.resolve})

__all__ = ["date", "number", "pack", "period", "profile", "quantity"]
