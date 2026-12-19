from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.finance.loan import schedule

REPRODUCIBLE = settings(derandomize=True, database=None, deadline=None)
PRINCIPALS = st.integers(min_value=1, max_value=10**12)
RATES = st.decimals(min_value=0, max_value=Decimal("0.3"), places=4)
MONTHS = st.integers(min_value=1, max_value=480)


@REPRODUCIBLE
@given(PRINCIPALS, RATES, MONTHS, st.sampled_from(schedule.METHODS), st.integers(0, 2))
def test_a_schedule_repays_exactly_the_principal(
    principal: int, rate: Decimal, months: int, method: schedule.Method, places: int
) -> None:
    plan = schedule.generate(principal, rate, months, method=method, places=places)
    assert sum(row.principal for row in plan.rows) == plan.principal
    assert plan.rows[-1].balance == 0
    assert all(row.balance >= 0 and row.interest >= 0 for row in plan.rows)
    assert all(row.payment == row.interest + row.principal for row in plan.rows)
    assert plan.total_payment == plan.total_interest + plan.principal
