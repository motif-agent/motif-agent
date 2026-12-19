"""The Korean language pack."""

from tystio.agent.app.pack import Pack
from tystio.agent.blocks import date as dates
from tystio.agent.blocks import normalize
from tystio.agent.sdk.profile import Profile
from tystio.packs.ko import _tools, date, hangul, number, period, quantity, text

pack = Pack("ko", group="language", languages=["ko"], license="Apache-2.0")
pack.tool(name="number.parse", key_scope="call")(_tools.parse_number)
pack.tool(name="number.extract", key_scope="call")(_tools.extract_numbers)
pack.tool(name="period.parse", key_scope="call")(_tools.parse_period)
pack.tool(name="quantity.parse", key_scope="call")(_tools.parse_quantity)
pack.tool(name="hangul.decompose", key_scope="call")(_tools.decompose_hangul)
pack.tool(name="hangul.compose", key_scope="call")(_tools.compose_hangul)

profile = Profile("ko", {dates.rules: date.resolve, normalize.steps: text.STEPS})

__all__ = ["date", "hangul", "number", "pack", "period", "profile", "quantity", "text"]
