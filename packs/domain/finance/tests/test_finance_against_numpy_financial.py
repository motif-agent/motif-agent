"""NPV, IRR and annuity schedules agree with numpy-financial within the rounding of floats."""

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.finance.loan import schedule
from tystio.packs.finance.valuation import irr, npv

npf = pytest.importorskip("numpy_financial")

CORPUS = settings(max_examples=200, derandomize=True, database=None, deadline=None)
CENT = Decimal("0.01")
RATES = st.decimals(min_value="-0.5", max_value="1", places=4)
FLOWS = st.lists(st.integers(min_value=-(10**9), max_value=10**9), min_size=1, max_size=30)
OUTLAY = st.integers(min_value=1, max_value=10**9)
LOWEST_RATE = Decimal("-0.99")
HIGHEST_RATE = Decimal(1000)
HALF_CENT = 0.005
RETURNS = st.lists(st.integers(min_value=0, max_value=10**9), min_size=1, max_size=30).filter(any)


@CORPUS
@given(RATES, FLOWS)
def test_npv_agrees_with_numpy_financial(rate: Decimal, flows: list[int]) -> None:
    expected = Decimal(repr(float(npf.npv(float(rate), flows))))
    # Why: a float keeps about 15 digits, so allow that much of the largest discounted flow.
    largest = sum((abs(Decimal(flow)) for flow in flows), Decimal(0)) / (1 + rate) ** len(flows)
    allowed = CENT + largest * Decimal("1e-12") + max(abs(expected), Decimal(1)) * Decimal("1e-12")
    assert abs(npv.calculate(rate, flows) - expected) <= allowed


@CORPUS
@given(OUTLAY, RETURNS)
def test_irr_finds_the_rate_numpy_financial_finds_for_a_conventional_investment(
    outlay: int, returns: list[int]
) -> None:
    flows = [-outlay, *returns]
    expected = Decimal(repr(float(npf.irr(flows))))
    if not LOWEST_RATE < expected < HIGHEST_RATE:
        with pytest.raises(ValueError, match="no rate from -0.99 to 1000"):
            irr.calculate(flows)
        return
    assert abs(irr.calculate(flows) - expected) <= Decimal("1e-6") * max(Decimal(1), abs(expected))


@CORPUS
@given(
    st.integers(min_value=1, max_value=10**10),
    st.decimals(min_value="0", max_value="0.3", places=4),
    st.integers(min_value=1, max_value=360),
)
def test_an_annuity_pays_what_numpy_financial_computes(
    principal: int, annual_rate: Decimal, months: int
) -> None:
    plan = schedule.generate(principal, annual_rate, months)
    monthly = float(annual_rate) / 12
    level = Decimal(repr(float(-npf.pmt(monthly, months, principal))))
    assert abs(plan.rows[0].payment - level) <= CENT + level * Decimal("1e-12")
    interest = Decimal(repr(float(-npf.ipmt(monthly, 1, months, principal))))
    assert abs(plan.rows[0].interest - interest) <= CENT + interest * Decimal("1e-12")
    # Why: each payment is rounded to the cent; the last row clears that shortfall with interest.
    rounding = Decimal(repr(abs(float(npf.fv(monthly, months, HALF_CENT, 0)))))
    assert abs(plan.total_payment - level * months) <= rounding + CENT * months
