"""The antimoneylaundering pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.antimoneylaundering import _tools

pack = Pack("antimoneylaundering", group="governance", license="Apache-2.0")
pack.tool(name="currency.evaluate")(_tools.evaluate_currency)
pack.tool(name="suspicious.evaluate")(_tools.evaluate_suspicious)
pack.tool(name="diligence.evaluate")(_tools.evaluate_diligence)
