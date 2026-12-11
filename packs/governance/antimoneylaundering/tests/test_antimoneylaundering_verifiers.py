from typing import Any

import pytest

from motif.agent.core.values import json_object
from motif.agent.sdk import Diagnostic, Verdict, VerificationResult
from motif.agent.sdk.testing import verified
from motif.packs.antimoneylaundering import CurrencyVerifier, currency


def released() -> dict[str, Any]:
    won = {"currency": "KRW"}
    return json_object(
        currency.evaluate(
            [
                {"customer": "A", "day": "2026-12-01", "direction": "received",
                 "amount": {"amount": "6000000", **won}},
                {"customer": "A", "day": "2026-12-01", "direction": "received",
                 "amount": {"amount": "4000000", **won}},
                {"customer": "B", "day": "2026-12-01", "direction": "paid",
                 "amount": {"amount": "3000000", **won}},
            ]
        )
    )  # fmt: skip


def codes(result: VerificationResult) -> list[tuple[str, str]]:
    return [(item.code, item.target) for item in result.diagnostics]


def test_the_verifier_declares_itself() -> None:
    verifier = CurrencyVerifier("cash")
    assert (verifier.dimension_id, verifier.verifier_id, verifier.verifier_version) == (
        "cash",
        "currency-report",
        "1",
    )


async def test_released_totals_pass_alone_or_inside_a_larger_value() -> None:
    assert await verified(CurrencyVerifier("c"), released()) == VerificationResult(Verdict.PASS)
    nested = {"day": {"cash": released()}}
    assert (await verified(CurrencyVerifier("c", field="day.cash"), nested)).verdict is Verdict.PASS


async def test_a_wrong_total_and_report_flags_fail() -> None:
    wrong = released()
    wrong["totals"][0]["amount"]["amount"] = "9000000"
    wrong["totals"][0]["report"] = False
    wrong["report"] = False
    wrong["applied"] = []
    result = await verified(CurrencyVerifier("c"), wrong)
    assert codes(result) == [
        ("amount_mismatch", "totals.0.amount"),
        ("report_mismatch", "totals.0.report"),
        ("report_mismatch", "report"),
        ("applied_mismatch", "applied"),
    ]


async def test_a_wrong_due_date_fails() -> None:
    wrong = released()
    assert [total["due"] for total in wrong["totals"]] == ["2026-12-31", None]
    wrong["totals"][0]["due"] = "2027-01-01"
    wrong["totals"][1]["due"] = "2026-12-31"
    result = await verified(CurrencyVerifier("c"), wrong)
    assert codes(result) == [("due_mismatch", "totals.0.due"), ("due_mismatch", "totals.1.due")]
    wrong["totals"][0].pop("due")
    result = await verified(CurrencyVerifier("c"), wrong)
    assert result.verdict is Verdict.UNKNOWN
    assert codes(result) == [("field_missing", "totals.0.due")]


async def test_missing_or_misordered_totals_fail() -> None:
    short = released()
    short["totals"] = short["totals"][1:]
    result = await verified(CurrencyVerifier("c", field=None), short)
    assert codes(result) == [("totals_mismatch", "totals"), ("totals_mismatch", "totals.0")]


@pytest.mark.parametrize(
    ("change", "verdict", "diagnostic"),
    [
        (lambda r: r.pop("totals"), Verdict.UNKNOWN, ("field_missing", "totals")),
        (
            lambda r: r["totals"][0].pop("report"),
            Verdict.UNKNOWN,
            ("field_missing", "totals.0.report"),
        ),
        (lambda r: r.update(totals={}), Verdict.FAIL, ("field_invalid", "totals")),
        (lambda r: r.update(report="yes"), Verdict.FAIL, ("field_invalid", "report")),
        (lambda r: r.update(transactions="A"), Verdict.FAIL, ("field_invalid", "transactions")),
        (lambda r: r["totals"].__setitem__(0, 1), Verdict.FAIL, ("field_invalid", "totals.0")),
        (
            lambda r: r["totals"][0].update(amount="10000000"),
            Verdict.FAIL,
            ("field_invalid", "totals.0.amount"),
        ),
    ],
)  # fmt: skip
async def test_unreadable_releases_are_not_passed(
    change: Any, verdict: Verdict, diagnostic: tuple[str, str]
) -> None:
    value = released()
    change(value)
    result = await verified(CurrencyVerifier("c"), value)
    assert (result.verdict, codes(result)) == (verdict, [diagnostic])


async def test_a_value_that_is_not_a_release_is_not_passed() -> None:
    assert codes(await verified(CurrencyVerifier("c"), [1])) == [("field_invalid", "")]
    inside = await verified(CurrencyVerifier("c", field="a"), {"a": 1})
    assert codes(inside) == [("field_invalid", "a")]
    missing = await verified(CurrencyVerifier("c", field="a.b"), {"a": 1})
    assert missing == VerificationResult(Verdict.UNKNOWN, (Diagnostic("field_missing", "a.b"),))
