"""The Korean language pack."""

from motif.agent.app.pack import Pack
from motif.agent.blocks import date as dates
from motif.agent.blocks import normalize
from motif.agent.sdk.profile import Profile
from motif.packs.ko import _tools, date, hangul, number, period, quantity, text

pack = Pack("ko", group="language", languages=["ko"], license="Apache-2.0")
pack.tool(name="number.parse")(_tools.parse_number)
pack.tool(name="number.extract")(_tools.extract_numbers)
pack.tool(name="period.parse")(_tools.parse_period)
pack.tool(name="quantity.parse")(_tools.parse_quantity)
pack.tool(name="hangul.decompose")(_tools.decompose_hangul)
pack.tool(name="hangul.compose")(_tools.compose_hangul)

profile = Profile("ko", {dates.rules: date.resolve, normalize.steps: text.STEPS})

__all__ = ["date", "hangul", "number", "pack", "period", "profile", "quantity", "text"]
