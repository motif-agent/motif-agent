import copy
import random
from decimal import Decimal
from typing import Any

import pytest

from motif.agent.core.digest import snapshot_of
from motif.agent.sdk import Diagnostic, Verdict, VerificationResult
from motif.packs.finance import InterestVerifier, RepaymentVerifier, interest, schedule


class NoCalls:
    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError("verifier must not call out")

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError("verifier must not call out")


async def verified(verifier: Any, subject: Any) -> VerificationResult:
    result: VerificationResult = await verifier.verify(NoCalls(), snapshot_of(subject), ())
    return result


def released(method: schedule.Method = "annuity", **options: Any) -> dict[str, Any]:
    return schedule.generate("100000000", "0.05", 12, method=method, places=0, **options).to_dict()


def codes(result: VerificationResult) -> list[tuple[str, str]]:
    return [(item.code, item.target) for item in result.diagnostics]


def test_the_verifiers_declare_themselves() -> None:
    repayments = RepaymentVerifier("loan.schedule")
    amounts = InterestVerifier("loan.interest", verifier_id="interest")
    assert (repayments.dimension_id, repayments.verifier_id, repayments.verifier_version) == (
        "loan.schedule",
        "repayment-schedule",
        "1",
    )
    assert (amounts.dimension_id, amounts.verifier_id, amounts.verifier_version) == (
        "loan.interest",
        "interest",
        "2",
    )


@pytest.mark.parametrize("method", schedule.METHODS)
async def test_generated_schedules_pass(method: schedule.Method) -> None:
    result = await verified(RepaymentVerifier("loan"), released(method))
    assert result == VerificationResult(Verdict.PASS)


async def test_a_schedule_inside_a_larger_value_passes() -> None:
    subject = {"loan": {"schedule": released()}, "note": "ok"}
    result = await verified(RepaymentVerifier("loan", field="loan.schedule"), subject)
    assert result.verdict is Verdict.PASS


async def test_a_wrong_interest_figure_fails() -> None:
    plan = released()
    plan["rows"][2]["interest"] = "348659"
    result = await verified(RepaymentVerifier("loan"), plan)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == [
        ("interest_mismatch", "rows.2.interest"),
        ("payment_mismatch", "rows.2.payment"),
    ]
    assert result.diagnostics[0].detail == "expected 348658"


async def test_a_wrong_balance_and_a_missed_payoff_fail() -> None:
    plan = released()
    plan["rows"][4]["balance"] = "58938841"
    plan["rows"][-1]["principal"] = "8525228"
    plan["rows"][-1]["payment"] = "8560750"
    result = await verified(RepaymentVerifier("loan", field=None), plan)
    assert codes(result) == [
        ("balance_mismatch", "rows.4.balance"),
        ("balance_mismatch", "rows.5.balance"),
        ("balance_mismatch", "rows.11.balance"),
        ("principal_mismatch", "rows"),
    ]


async def test_an_unpaid_balance_fails() -> None:
    plan = released()
    plan["rows"][-1].update(principal="8525228", payment="8560750", balance="1")
    result = await verified(RepaymentVerifier("loan"), plan)
    assert codes(result) == [("balance_unpaid", "rows"), ("principal_mismatch", "rows")]


async def test_missing_and_misnumbered_rows_fail() -> None:
    plan = released()
    plan["rows"] = plan["rows"][:6] + plan["rows"][7:]
    result = await verified(RepaymentVerifier("loan"), plan)
    assert ("schedule_mismatch", "rows") in codes(result)
    assert ("schedule_mismatch", "rows.6.period") in codes(result)
    extra = released()
    extra["months"] = 11
    assert ("schedule_mismatch", "rows") in codes(await verified(RepaymentVerifier("x"), extra))


async def test_a_schedule_under_the_wrong_method_fails() -> None:
    plan = released("principal")
    plan["method"] = "annuity"
    result = await verified(RepaymentVerifier("loan", field=None), plan)
    assert {code for code, _ in codes(result)} <= {"method_mismatch", "diagnostics_omitted"}
    assert codes(result)[0] == ("method_mismatch", "rows.0.principal")


async def test_figures_released_as_numbers_are_read() -> None:
    plan = schedule.generate(1200, "0.12", 3, places=0).to_dict()
    for row in plan["rows"]:
        for key in ("payment", "interest", "principal", "balance"):
            row[key] = int(row[key])
    plan["principal"], plan["annual_rate"] = 1200, 0.12
    assert (await verified(RepaymentVerifier("loan"), plan)).verdict is Verdict.PASS


@pytest.mark.parametrize(
    ("change", "verdict", "diagnostic"),
    [
        (lambda plan: plan.pop("rows"), Verdict.UNKNOWN, ("field_missing", "rows")),
        (
            lambda plan: plan["rows"][1].pop("balance"),
            Verdict.UNKNOWN,
            ("field_missing", "rows.1.balance"),
        ),
        (lambda plan: plan.update(method="balloon"), Verdict.FAIL, ("field_invalid", "method")),
        (lambda plan: plan.update(principal="abc"), Verdict.FAIL, ("field_invalid", "principal")),
        (lambda plan: plan.update(principal=True), Verdict.FAIL, ("field_invalid", "principal")),
        (lambda plan: plan.update(principal=None), Verdict.FAIL, ("field_invalid", "principal")),
        (
            lambda plan: plan.update(annual_rate="Infinity"),
            Verdict.FAIL,
            ("field_invalid", "annual_rate"),
        ),
        (lambda plan: plan.update(months="12"), Verdict.FAIL, ("field_invalid", "months")),
        (lambda plan: plan.update(rows={}), Verdict.FAIL, ("field_invalid", "rows")),
        (lambda plan: plan.update(annual_rate="2"), Verdict.FAIL, ("field_invalid", "rows")),
        (
            lambda plan: plan["rows"].__setitem__(0, "row"),
            Verdict.FAIL,
            ("field_invalid", "rows.0"),
        ),
        (
            lambda plan: plan["rows"][0].update(period=1.0),
            Verdict.FAIL,
            ("field_invalid", "rows.0.period"),
        ),
    ],
)
async def test_unreadable_schedules_are_not_passed(
    change: Any, verdict: Verdict, diagnostic: tuple[str, str]
) -> None:
    plan = copy.deepcopy(released())
    change(plan)
    result = await verified(RepaymentVerifier("loan"), plan)
    assert result.verdict is verdict
    assert codes(result) == [diagnostic]


async def test_a_released_value_that_is_not_a_schedule_is_not_passed() -> None:
    assert codes(await verified(RepaymentVerifier("loan"), ["rows"])) == [("field_invalid", "")]
    missing = await verified(RepaymentVerifier("loan", field="loan.schedule"), {"loan": 1})
    assert missing == VerificationResult(
        Verdict.UNKNOWN, (Diagnostic("field_missing", "loan.schedule"),)
    )
    inside = await verified(RepaymentVerifier("loan", field="loan"), {"loan": {"method": "x"}})
    assert codes(inside) == [("field_invalid", "loan.method")]


def interest_released(**options: Any) -> dict[str, Any]:
    return interest.calculate("10000000", "0.05", "2026-01-01", "2026-07-01", **options).to_dict()


@pytest.mark.parametrize("convention", interest.CONVENTIONS)
async def test_released_interest_passes(convention: interest.Convention) -> None:
    result = await verified(InterestVerifier("i"), interest_released(convention=convention))
    assert result == VerificationResult(Verdict.PASS)


async def test_interest_without_places_or_days_is_checked_to_two_places() -> None:
    plain = interest_released()
    del plain["places"], plain["days"], plain["basis"]
    assert (await verified(InterestVerifier("i"), plain)).verdict is Verdict.PASS
    plain["amount"] = "247945"
    result = await verified(InterestVerifier("i"), plain)
    assert codes(result) == [("interest_mismatch", "amount")]
    assert result.diagnostics[0].detail == "expected 247945.21"


async def test_a_wrong_basis_fails() -> None:
    wrong = interest_released()
    wrong["basis"] = 360
    result = await verified(InterestVerifier("i"), wrong)
    assert codes(result) == [("basis_mismatch", "basis")]
    assert result.diagnostics[0].detail == "expected 365"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("days", True),
        ("days", "181"),
        ("basis", "365"),
        ("places", True),
        ("places", 2.0),
        ("start", 20260101),
        ("end", None),
        ("convention", ["act365"]),
        ("principal", "1e999999"),
        ("rate", "0." + "0" * 200 + "5"),
    ],
)
async def test_interest_figures_of_the_wrong_type_are_invalid(key: str, value: Any) -> None:
    wrong = interest_released()
    wrong[key] = value
    result = await verified(InterestVerifier("i"), wrong)
    assert codes(result) == [("field_invalid", key)]


async def test_wrong_interest_and_days_fail() -> None:
    wrong = interest_released()
    wrong.update(amount="247945.00", days=180)
    result = await verified(InterestVerifier("i", field=None), wrong)
    assert codes(result) == [("days_mismatch", "days"), ("interest_mismatch", "amount")]
    assert result.diagnostics[1].detail == "expected 247945.21"


async def test_unreadable_interest_is_not_passed() -> None:
    nested = {"loan": {"interest": interest_released()}}
    nested["loan"]["interest"]["convention"] = "act366"
    result = await verified(InterestVerifier("i", field="loan.interest"), nested)
    assert codes(result) == [("field_invalid", "loan.interest")]
    assert "convention" in result.diagnostics[0].detail
    absent = interest_released()
    del absent["amount"]
    assert await verified(InterestVerifier("i"), absent) == VerificationResult(
        Verdict.UNKNOWN, (Diagnostic("field_missing", "amount"),)
    )
    bad = interest_released()
    bad["amount"] = "x"
    assert codes(await verified(InterestVerifier("i"), bad)) == [("field_invalid", "amount")]
    late = interest_released()
    late["end"] = "2025-01-01"
    assert codes(await verified(InterestVerifier("i"), late)) == [("field_invalid", "")]


async def test_a_schedule_too_large_to_recompute_is_invalid_not_a_crash() -> None:
    plan = released()
    plan.update(principal="1e60", places=12)
    result = await verified(RepaymentVerifier("loan.schedule"), plan)
    assert result.verdict is Verdict.FAIL
    assert ("field_invalid", "rows") in codes(result)


@pytest.mark.parametrize(
    ("balance", "target"),
    [
        ("1E+100", "rows.1.interest"),
        ("1e60", "rows.1.interest"),
        ("1e999999", "rows.0.balance"),
        ("9" * 200, "rows.0.balance"),
    ],
)
async def test_a_huge_row_balance_is_invalid_not_a_crash(balance: str, target: str) -> None:
    plan = released()
    plan["rows"][0]["balance"] = balance
    result = await verified(RepaymentVerifier("loan"), plan)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == [("field_invalid", target)]


METHODS: tuple[schedule.Method, ...] = ("annuity", "principal", "bullet")


async def test_generated_schedules_pass_across_many_loans() -> None:
    generator = random.Random(20261208)
    verifier = RepaymentVerifier("loan")
    rates = ["0.07", "0.055", "0.0789", "0.12", "0.035", "0.001", "1e-45", "0"]
    for _ in range(200):
        places = generator.choice([0, 2, 3])
        principal = Decimal(generator.randrange(1, 10**9)).scaleb(-places)
        plan = schedule.generate(
            principal,
            generator.choice(rates),
            generator.choice([1, 2, 3, 12, 36, 120]),
            method=generator.choice(METHODS),
            places=places,
        )
        result = await verified(verifier, plan.to_dict())
        assert result == VerificationResult(Verdict.PASS), plan.to_dict()


async def test_a_half_cent_interest_schedule_passes() -> None:
    plan = schedule.generate("162", "0.07", 1).to_dict()
    assert (await verified(RepaymentVerifier("loan"), plan)).verdict is Verdict.PASS
