"""The Korean language pack."""

from motif.agent.packkit import Pack, Profile, date_rules, normalize_steps
from motif.packs.ko import _tools, date, hangul, number, period, quantity, text

pack = Pack("ko", group="language", languages=["ko"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)
pack.tool(name="hangul.decompose")(_tools.decompose_hangul)
pack.tool(name="hangul.compose")(_tools.compose_hangul)

profile = Profile("ko", {date_rules: date.resolve, normalize_steps: text.STEPS})

__all__ = ["date", "hangul", "number", "pack", "period", "profile", "quantity", "text"]
