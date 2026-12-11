"""The Japanese language pack."""

from motif.agent.packkit import Pack, Profile, date_rules, normalize_steps
from motif.packs.ja import _tools, date, number, period, quantity, text

pack = Pack("ja", group="language", languages=["ja"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)

profile = Profile("ja", {date_rules: date.resolve, normalize_steps: text.STEPS})

__all__ = ["date", "number", "pack", "period", "profile", "quantity", "text"]
