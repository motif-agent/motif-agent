"""The finance pack: interest, loan repayment, net present value and internal rate of return.

``from motif.packs.finance import schedule; schedule.generate(Decimal("100000000"),
Decimal("0.05"), 12)``. Everything is computed with ``Decimal``, deterministically and without
model calls. Rates are fractions (0.05 is 5%); money is rounded to ``places`` decimals
(default 2, 0 for KRW) with ROUND_HALF_UP. Agents get ``finance.interest.calculate``,
``finance.repayment.calculate``, ``finance.schedule.generate``, ``finance.npv.calculate`` and
``finance.irr.calculate`` once an app includes ``pack``; they take and give amounts as text.
``RepaymentVerifier`` and ``InterestVerifier`` recompute released figures.
"""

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
