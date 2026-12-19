"""Decimal interest, repayment, NPV and IRR; rates are fractions (0.05 is 5%)."""

from tystio.agent.app.pack import Pack
from tystio.packs.finance import _tools, loan, valuation

pack = Pack("finance", group="domain", license="Apache-2.0")
pack.tool(name="interest.calculate", key_scope="call")(_tools.calculate_interest)
pack.tool(name="repayment.calculate", key_scope="call")(_tools.calculate_repayment)
pack.tool(name="schedule.generate", key_scope="call")(_tools.generate_schedule)
pack.tool(name="npv.calculate", key_scope="call")(_tools.calculate_npv)
pack.tool(name="irr.calculate", key_scope="call")(_tools.calculate_irr)

__all__ = ["loan", "pack", "valuation"]
