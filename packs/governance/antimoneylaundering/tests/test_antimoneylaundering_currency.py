from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from motif.agent.contracts import Money
from motif.packs.antimoneylaundering import currency
from motif.packs.antimoneylaundering._rules.y2026 import currency as rules
from motif.packs.antimoneylaundering.currency import CashTransaction, Direction


def cash(customer: str, day: str, direction: str, amount: str) -> dict[str, Any]:
    return {
        "customer": customer,
        "day": day,
        "direction": direction,
        "amount": {"amount": amount, "currency": "KRW"},
    }


def summary(report: currency.CurrencyReport) -> list[tuple[str, str, str, str, int, bool]]:
    return [
        (t.customer, t.day.isoformat(), t.direction.value, str(t.amount.amount), t.count, t.report)
        for t in report.totals
    ]


def test_cash_reaching_ten_million_won_in_one_business_day_is_reported() -> None:
    result = currency.evaluate(
        [
            cash("A", "2026-12-01", "received", "6000000"),
            cash("A", "2026-12-01", "received", "4000000"),
            cash("A", "2026-12-01", "paid", "9999999"),
            cash("A", "2026-12-02", "received", "5000000"),
        ]
    )
    assert summary(result) == [
        ("A", "2026-12-01", "paid", "9999999", 1, False),
        ("A", "2026-12-01", "received", "10000000", 2, True),
        ("A", "2026-12-02", "received", "5000000", 1, False),
    ]
    assert result.report is True
    assert result.applied == ("cash_threshold",)
    assert result.sources == ("특정금융정보법 제4조의2제1항, 같은 법 시행령 제8조의2",)
    assert result.totals[1].applied == ("cash_threshold",)


def test_payments_and_receipts_are_not_netted_and_customers_are_kept_apart() -> None:
    result = currency.evaluate(
        [
            cash("B", "2026-12-01", "received", "9000000"),
            cash("B", "2026-12-01", "paid", "9000000"),
            cash("C", "2026-12-01", "received", "9000000"),
        ]
    )
    assert [t.report for t in result.totals] == [False, False, False]
    assert [t.customer for t in result.totals] == ["B", "B", "C"]
    assert result.report is False


def test_the_threshold_applies_from_july_2019() -> None:
    assert rules.RULES[0].amount == Money(Decimal(10000000), "KRW")
    assert rules.RULES[0].effective.start == date(2019, 7, 1)
    assert currency.evaluate([cash("A", "2019-07-01", "paid", "10000000")]).report is True
    with pytest.raises(ValueError, match="day: thresholds are recorded from 2019-07-01"):
        currency.evaluate([cash("A", "2019-06-28", "paid", "10000000")])


def test_no_transactions_report_nothing() -> None:
    empty = currency.evaluate([])
    assert (empty.totals, empty.report, empty.applied, empty.sources) == ((), False, (), ())


def test_transactions_may_be_given_as_values() -> None:
    paid = CashTransaction(
        "A",
        datetime(2026, 12, 1, 15),
        Direction.PAID,
        Money(Decimal("10000000.00"), "KRW"),
    )
    assert paid.direction is Direction.PAID and paid.day == date(2026, 12, 1)
    assert [d.value for d in (Direction.PAID, Direction.RECEIVED)] == ["paid", "received"]
    assert currency.evaluate((paid,)).report is True


@pytest.mark.parametrize(
    ("transactions", "message"),
    [
        ("A", "transactions: must be a list of cash transactions"),
        ({"customer": "A"}, "transactions: must be a list of cash transactions"),
        (["A"], r"transactions\[0\]: must be a cash transaction or object"),
        (
            [cash("", "2026-12-01", "paid", "1")],
            r"transactions\[0\]: .*customer: must be non-empty",
        ),
        ([cash("A", "2026-12-01", "lent", "1")], r"transactions\[0\]: .*direction: must be one of"),
        ([cash("A", "12/01", "paid", "1")], r"transactions\[0\]: .*day: '12/01' is not an ISO"),
        (
            [cash("A", "2026-12-01", "paid", "-1")],
            r"transactions\[0\]: .*amount.amount: must be a finite amount",
        ),
        (
            [cash("A", "2026-12-01", "paid", "x")],
            r"transactions\[0\]: .*amount.amount: 'x' is not a decimal number",
        ),
        (
            [cash("A", "2026-12-01", "paid", "1E+40")],
            r"transactions\[0\]: .*amount.amount: must be below 1E\+30",
        ),
    ],
)
def test_unreadable_transactions_are_refused(transactions: Any, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/antimoneylaundering/currency.py: {message}"):
        currency.evaluate(transactions)


def test_foreign_cash_and_too_many_transactions_are_refused() -> None:
    dollars = cash("A", "2026-12-01", "paid", "10000")
    dollars["amount"]["currency"] = "USD"
    with pytest.raises(ValueError, match="amount: cash must be counted in KRW"):
        currency.evaluate([dollars])
    with pytest.raises(ValueError, match="transactions: must be at most 10000"):
        currency.evaluate([dollars] * (currency.MAX_TRANSACTIONS + 1))


def test_a_total_just_below_the_threshold_is_not_rounded_up_to_it() -> None:
    below = "9999999.99999999999999999999999"
    found = currency.evaluate(
        [
            {
                "customer": "a",
                "day": "2024-01-02",
                "direction": "paid",
                "amount": {"amount": below, "currency": "KRW"},
            }
        ]
    )
    assert found.totals[0].amount.amount == Decimal(below)
    assert not found.report


def test_amounts_too_far_apart_to_sum_exactly_are_refused() -> None:
    cash = {"customer": "a", "day": "2024-01-02", "direction": "paid"}
    with pytest.raises(ValueError, match="cannot be summed exactly"):
        currency.evaluate(
            [
                {**cash, "amount": {"amount": "1E+30", "currency": "KRW"}},
                {**cash, "amount": {"amount": "1E-40", "currency": "KRW"}},
            ]
        )
