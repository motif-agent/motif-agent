"""Decimal interest, repayment, NPV and IRR; rates are fractions (0.05 is 5%)."""

from motif.agent.app.pack import Pack
from motif.packs.finance import _tools, interest, irr, npv, repayment, schedule
from motif.packs.finance.verifiers import InterestVerifier, RepaymentVerifier

pack = Pack("finance", group="domain", license="Apache-2.0")
pack.tool(name="interest.calculate")(_tools.calculate_interest)
pack.tool(name="repayment.calculate")(_tools.calculate_repayment)
pack.tool(name="schedule.generate")(_tools.generate_schedule)
pack.tool(name="npv.calculate")(_tools.calculate_npv)
pack.tool(name="irr.calculate")(_tools.calculate_irr)

__all__ = [
    "InterestVerifier",
    "RepaymentVerifier",
    "interest",
    "irr",
    "npv",
    "pack",
    "repayment",
    "schedule",
]
