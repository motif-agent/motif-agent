"""ISO 20022 payment messages (pain.001, pacs.008, camt.053, pain.002), IBAN, BIC, LEI, ISO 4217."""

from tystio.agent.app.pack import Pack
from tystio.packs.iso20022 import _tools, amount, currency, identifier, message, totals, verifiers
from tystio.packs.iso20022.verifiers import TotalsVerifier

pack = Pack("iso20022", group="protocol", license="Apache-2.0")
pack.tool(name="message.parse", key_scope="call")(_tools.parse_message)
pack.tool(name="totals.reconcile", key_scope="call")(_tools.reconcile_totals)
pack.tool(name="iban.validate", key_scope="call")(_tools.validate_iban)
pack.tool(name="bic.validate", key_scope="call")(_tools.validate_bic)
pack.tool(name="lei.validate", key_scope="call")(_tools.validate_lei)
pack.tool(name="currency.validate", key_scope="call")(_tools.validate_currency)
pack.tool(name="amount.validate", key_scope="call")(_tools.validate_amount)

__all__ = [
    "TotalsVerifier",
    "amount",
    "currency",
    "identifier",
    "message",
    "pack",
    "totals",
    "verifiers",
]
