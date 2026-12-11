from decimal import Decimal

import pytest

from motif.agent.core.values import json_value
from motif.packs.finance.loan import repayment, schedule

SCHEDULE = "packs/finance/loan/schedule.py"

LOAN = Decimal("100000000")
RATE = Decimal("0.05")


def balanced(plan: schedule.Schedule) -> None:
    assert [row.period for row in plan.rows] == list(range(1, plan.months + 1))
    assert plan.rows[-1].balance == 0
    assert sum(row.principal for row in plan.rows) == plan.principal
    for row in plan.rows:
        assert row.payment == row.interest + row.principal


def test_an_annuity_of_one_hundred_million_won_at_five_percent_for_a_year() -> None:
    plan = schedule.generate(LOAN, RATE, 12, places=0)
    balanced(plan)
    assert {row.payment for row in plan.rows[:-1]} == {Decimal("8560748")}
    assert plan.rows[0].interest == Decimal("416667")
    assert plan.rows[0].principal == Decimal("8144081")
    assert plan.rows[-1].payment == Decimal("8560751")
    assert plan.total_payment == Decimal("102728979")
    assert plan.total_interest == Decimal("2728979")


def test_the_annuity_in_minor_units_by_default() -> None:
    plan = schedule.generate("100000000", "0.05", 12)
    balanced(plan)
    assert plan.rows[0].payment == Decimal("8560748.18")
    assert plan.total_interest == Decimal("2728978.14")
    assert json_value(plan)["rows"][-1] == {
        "period": 12,
        "payment": "8560748.16",
        "interest": "35521.78",
        "principal": "8525226.38",
        "balance": "0.00",
    }
    assert json_value(plan)["principal"] == "100000000.00"


def test_equal_principal_repays_the_same_principal_each_month() -> None:
    plan = schedule.generate(LOAN, RATE, 12, method="principal", places=0)
    balanced(plan)
    assert {row.principal for row in plan.rows[:-1]} == {Decimal("8333333")}
    assert plan.rows[-1].principal == Decimal("8333337")
    assert plan.rows[0].payment == Decimal("8750000")
    assert [row.payment for row in plan.rows] == sorted(
        (row.payment for row in plan.rows), reverse=True
    )


def test_a_bullet_loan_pays_interest_then_everything_at_the_end() -> None:
    plan = schedule.generate(LOAN, RATE, 12, method="bullet", places=0)
    balanced(plan)
    assert {row.payment for row in plan.rows[:-1]} == {Decimal("416667")}
    assert plan.rows[-1].payment == Decimal("100416667")
    assert plan.total_interest == Decimal("416667") * 12


def test_without_interest_the_loan_is_split_evenly() -> None:
    plan = schedule.generate(1200, 0, 12, places=0)
    balanced(plan)
    assert {row.payment for row in plan.rows} == {Decimal("100")}
    assert plan.total_interest == 0


@pytest.mark.parametrize("method", schedule.METHODS)
def test_rounded_up_parts_never_repay_more_than_is_owed(method: schedule.Method) -> None:
    plan = schedule.generate(3, 0, 5, method=method, places=0)
    balanced(plan)
    assert all(row.balance >= 0 for row in plan.rows)


@pytest.mark.parametrize("method", schedule.METHODS)
@pytest.mark.parametrize("months", [1, 2, 7, 36, 360])
def test_every_schedule_balances(method: schedule.Method, months: int) -> None:
    balanced(schedule.generate("123456789.01", "0.0789", months, method=method))


def test_a_one_month_loan_is_repaid_at_once() -> None:
    plan = schedule.generate(1000, "0.12", 1)
    assert [json_value(row) for row in plan.rows] == [
        {
            "period": 1,
            "payment": "1010.00",
            "interest": "10.00",
            "principal": "1000.00",
            "balance": "0.00",
        }
    ]


def test_repayment_summarises_the_schedule() -> None:
    summary = repayment.calculate(LOAN, RATE, 12, places=0)
    assert json_value(summary) == {
        "method": "annuity",
        "principal": "100000000",
        "annual_rate": "0.05",
        "months": 12,
        "payment": "8560748",
        "last_payment": "8560751",
        "total_payment": "102728979",
        "total_interest": "2728979",
    }
    equal = repayment.calculate(LOAN, RATE, 12, method="principal", places=0)
    assert (equal.payment, equal.total_interest) == (Decimal("8750000"), Decimal("2708333"))


@pytest.mark.parametrize(
    ("arguments", "options", "message"),
    [
        ((LOAN, RATE, 0), {}, "months: must be from 1 to 1200"),
        ((LOAN, RATE, 1201), {}, "months: must be from 1 to 1200"),
        ((LOAN, RATE, True), {}, "months: must be an int"),
        ((LOAN, RATE, "12"), {}, "months: must be an int"),
        ((LOAN, "1.5", 12), {}, "annual_rate: must be a fraction"),
        ((-1, RATE, 12), {}, "principal: must not be negative"),
        (("100.005", RATE, 12), {}, "principal: has more than 2 decimal places"),
        ((LOAN, RATE, 12), {"method": "balloon"}, "method: 'balloon' must be one of"),
        ((LOAN, RATE, 12), {"places": 2.0}, "places: must be an int"),
    ],
)
def test_bad_arguments_are_refused(
    arguments: tuple[object, ...], options: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=f"^packs/finance/loan/schedule.py: {message}"):
        schedule.generate(*arguments, **options)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=f"^packs/finance/loan/repayment.py: {message}"):
        repayment.calculate(*arguments, **options)  # type: ignore[arg-type]


def test_an_amount_too_large_to_round_is_a_value_error() -> None:
    assert schedule.generate("1e20", "0.05", 12, places=12).rows[-1].balance == 0
    with pytest.raises(ValueError, match="too many digits for 12 decimal places"):
        schedule.generate("1e60", "0.05", 12, places=12)
    with pytest.raises(ValueError, match="too many digits"):
        repayment.calculate("1e60", "0.05", 12, places=12)


def test_interest_on_an_exact_half_cent_rounds_up() -> None:
    plan = schedule.generate("162", "0.07", 1)
    assert plan.rows[0].interest == Decimal("0.95")
    assert plan.rows[0].payment == Decimal("162.95")


@pytest.mark.parametrize("rate", ["1e-45", "1e-49", "1e-100"])
def test_a_tiny_positive_rate_gives_the_even_split(rate: str) -> None:
    plan = schedule.generate("1000", rate, 12)
    balanced(plan)
    assert plan.rows[0].payment == Decimal("83.33")
    assert plan.rows[-1].payment == Decimal("83.37")


def test_a_tiny_rate_on_a_large_loan_keeps_its_interest_share() -> None:
    plan = schedule.generate("1e25", "1e-20", 12, places=0)
    balanced(plan)
    assert plan.rows[0].payment == Decimal("833333333333333333337847")


def test_months_and_rates_beyond_the_bounds_are_refused() -> None:
    with pytest.raises(ValueError, match=f"^{SCHEDULE}: principal: must have at"):
        schedule.generate("1e101", "0.05", 12)
    with pytest.raises(ValueError, match=f"^{SCHEDULE}: annual_rate: must be at"):
        schedule.generate("1000", "0." + "0" * 200 + "1", 12)
