from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from tystio.agent.contracts import Money
from tystio.packs.antimoneylaundering import diligence
from tystio.packs.antimoneylaundering._rules.y2026 import diligence as rules


def won(amount: str) -> dict[str, str]:
    return {"amount": amount, "currency": "KRW"}


def test_a_new_account_always_calls_for_due_diligence() -> None:
    result = diligence.evaluate("account_opening", "2026-12-10")
    assert (result.required, result.threshold, result.amount) == (True, None, None)
    assert result.applied == ("account_opening",)
    assert result.sources == ("특정금융정보법 제5조의2제1항제1호",)
    assert diligence.evaluate("account_opening", "2026-12-10", amount=won("1")).required


@pytest.mark.parametrize(
    ("kind", "below", "at", "rule"),
    [
        ("wire_transfer", won("999999"), won("1000000"), "occasional_wire"),
        (
            "foreign_exchange",
            {"amount": "9999.99", "currency": "USD"},
            {"amount": "10000", "currency": "USD"},
            "occasional_foreign",
        ),
        ("other", won("9999999"), won("10000000"), "occasional_other"),
    ],
)
def test_occasional_transactions_call_for_due_diligence_from_the_threshold(
    kind: str, below: dict[str, str], at: dict[str, str], rule: str
) -> None:
    assert diligence.evaluate(kind, "2026-12-10", amount=below).required is False
    result = diligence.evaluate(kind, date(2026, 12, 10), amount=at)
    assert (result.required, result.applied) == (True, (rule,))
    assert result.threshold is not None and result.threshold.amount == Decimal(at["amount"])
    assert result.sources == ("특정금융정보법 제5조의2제1항제1호, 같은 법 시행령 제10조의3제1항",)


def test_money_values_are_accepted() -> None:
    result = diligence.evaluate("other", "2026-12-10", amount=Money(Decimal(10000000), "KRW"))
    assert result.amount == Money(Decimal(10000000), "KRW") and result.required


@pytest.mark.parametrize(
    ("kind", "on", "amount", "message"),
    [
        ("other", "2019-06-30", won("1"), "on: rules are recorded from 2019-07-01"),
        ("casino", "2026-12-10", won("1"), "kind: 'casino' must be one of"),
        (None, "2026-12-10", won("1"), "kind: None must be one of"),
        ("other", "2026-12-10", None, "amount: other needs an amount in KRW"),
        ("other", "2026-12-10", {"amount": "1", "currency": "USD"}, "amount: other is measured"),
        ("other", "2026-12-10", "10000000", "amount: must be Money or an object"),
        ("other", "2026-12-10", {"amount": "1", "currency": "won"}, "amount.currency: 'won'"),
        ("other", "2026-12-10", {"amount": True, "currency": "KRW"}, "amount.amount: must be a"),
        ("other", "2026-12-10", won("x" * 200), "amount.amount: must be at most 128"),
        ("other", 2026, won("1"), "on: must be a date or ISO 8601 text"),
        ("other", "9999-01-01", won("1"), "on: must not be after 9000-12-31"),
    ],
)
def test_unreadable_inputs_are_refused(kind: Any, on: Any, amount: Any, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/antimoneylaundering/diligence.py: {message}"):
        diligence.evaluate(kind, on, amount=amount)


def test_the_kinds_follow_the_rule_table() -> None:
    assert diligence.KINDS == ("account_opening", "wire_transfer", "foreign_exchange", "other")
    assert all(rule.term and "조" in rule.source for rule in rules.RULES)
