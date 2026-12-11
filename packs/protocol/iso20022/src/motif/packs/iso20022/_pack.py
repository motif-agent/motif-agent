"""The iso20022 pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.iso20022 import _tools

pack = Pack("iso20022", group="protocol", license="Apache-2.0")
pack.tool(name="message.parse")(_tools.parse_message)
pack.tool(name="totals.reconcile")(_tools.reconcile_totals)
pack.tool(name="iban.validate")(_tools.validate_iban)
pack.tool(name="bic.validate")(_tools.validate_bic)
pack.tool(name="lei.validate")(_tools.validate_lei)
pack.tool(name="currency.validate")(_tools.validate_currency)
pack.tool(name="amount.validate")(_tools.validate_amount)
