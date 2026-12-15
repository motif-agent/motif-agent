"""Korean anti-money laundering reports and due diligence: a decision aid, not legal advice."""

from motif.agent.app.pack import Pack
from motif.packs.antimoneylaundering import _tools, currency, diligence, suspicious, verifiers
from motif.packs.antimoneylaundering.verifiers import CurrencyVerifier

pack = Pack("antimoneylaundering", group="governance", license="Apache-2.0")
pack.tool(name="currency.evaluate", key_scope="call")(_tools.evaluate_currency)
pack.tool(name="suspicious.evaluate", key_scope="call")(_tools.evaluate_suspicious)
pack.tool(name="diligence.evaluate", key_scope="call")(_tools.evaluate_diligence)

__all__ = ["CurrencyVerifier", "currency", "diligence", "pack", "suspicious", "verifiers"]
