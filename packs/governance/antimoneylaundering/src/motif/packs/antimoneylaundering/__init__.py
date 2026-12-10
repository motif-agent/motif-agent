"""Korean anti-money laundering duties: cash and suspicious transaction reports, due diligence."""

from motif.agent.app.pack import Pack
from motif.packs.antimoneylaundering import _tools, currency, diligence, suspicious, verifiers
from motif.packs.antimoneylaundering.verifiers import CurrencyVerifier

pack = Pack("antimoneylaundering", group="governance", license="Apache-2.0")
pack.tool(name="currency.evaluate")(_tools.evaluate_currency)
pack.tool(name="suspicious.evaluate")(_tools.evaluate_suspicious)
pack.tool(name="diligence.evaluate")(_tools.evaluate_diligence)

__all__ = ["CurrencyVerifier", "currency", "diligence", "pack", "suspicious", "verifiers"]
