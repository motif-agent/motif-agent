from datetime import date, datetime
from typing import Any

import pytest

from tystio.packs.privacy import retention
from tystio.packs.privacy._checks import period_end
from tystio.packs.privacy._rules import Effective
from tystio.packs.privacy._rules.y2026 import retention as rules
from tystio.packs.privacy.retention import Obligation


def judged(starts: dict[str, Any], on: str, **options: Any) -> tuple[str, str | None, list[str]]:
    result = retention.evaluate(starts, on, **options)
    until = None if result.until is None else result.until.isoformat()
    return result.obligation.value, until, list(result.applied)


@pytest.mark.parametrize(
    ("start", "months", "end"),
    [
        (date(2021, 3, 15), 60, date(2026, 3, 15)),
        (date(2021, 1, 30), 1, date(2021, 2, 28)),
        (date(2021, 1, 31), 1, date(2021, 2, 28)),
        (date(2021, 2, 28), 1, date(2021, 3, 31)),
        (date(2020, 2, 28), 12, date(2021, 2, 28)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (date(2026, 12, 31), 12, date(2027, 12, 31)),
    ],
)
def test_periods_end_the_day_before_the_corresponding_day(
    start: date, months: int, end: date
) -> None:
    assert period_end(start, months) == end


def test_an_ecommerce_contract_record_is_kept_five_years_then_destroyed() -> None:
    record = {"contract": "2021-03-15"}
    assert judged(record, "2026-03-15", purpose_ended="2021-03-20") == (
        "retain",
        "2026-03-15",
        ["ecommerce_contract", "civil_period", "separate_storage"],
    )
    assert judged(record, "2026-03-16", purpose_ended="2021-03-20") == (
        "destroy",
        "2026-03-15",
        ["ecommerce_contract", "civil_period", "purpose_achieved"],
    )


@pytest.mark.parametrize(
    ("category", "start", "until", "rule"),
    [
        ("advertising", "2026-01-31", "2026-07-31", "ecommerce_advertising"),
        ("payment", "2022-05-02", "2027-05-02", "ecommerce_payment"),
        ("complaint", "2023-06-10", "2026-06-10", "ecommerce_complaint"),
        ("telecom_record", "2026-02-28", "2027-02-28", "telecom_record"),
        ("local_call_record", "2026-08-31", "2027-02-28", "local_call_record"),
        ("internet_log", "2026-11-30", "2027-02-28", "internet_log"),
        ("tax_book", "2021-03-31", "2026-03-31", "tax_records"),
        ("offshore_tax_book", "2021-03-31", "2028-03-31", "offshore_tax_records"),
        ("commercial_book", "2016-12-31", "2026-12-31", "commercial_books"),
        ("commercial_slip", "2021-12-31", "2026-12-31", "commercial_slips"),
    ],
)
def test_each_statutory_period_ends_on_its_last_day(
    category: str, start: str, until: str, rule: str
) -> None:
    on = date.fromisoformat(until)
    assert judged({category: start}, until) == ("retain", until, [rule, "civil_period"])
    after = date.fromordinal(on.toordinal() + 1).isoformat()
    assert judged({category: start}, after) == ("may_retain", None, [rule, "civil_period"])
    assert judged({category: start}, after, purpose_ended=start) == (
        "destroy",
        until,
        [rule, "civil_period", "purpose_achieved"],
    )


def test_a_record_held_under_two_laws_is_kept_for_the_longer_period() -> None:
    books = {"tax_book": "2021-03-31", "commercial_book": "2021-12-31"}
    assert judged(books, "2026-12-10", purpose_ended="2021-12-31") == (
        "retain",
        "2031-12-31",
        ["tax_records", "commercial_books", "civil_period", "separate_storage"],
    )
    assert judged(books, "2032-01-01", purpose_ended="2021-12-31")[:2] == ("destroy", "2031-12-31")


def test_an_unused_account_had_to_be_destroyed_only_while_the_rule_was_in_force() -> None:
    account = {"service_account": "2022-01-01"}
    assert judged(account, "2022-06-01") == (
        "may_retain",
        "2023-01-01",
        ["inactive_account", "civil_period"],
    )
    assert judged(account, "2023-01-02") == (
        "destroy_or_separate",
        "2023-01-01",
        ["inactive_account", "civil_period"],
    )
    assert judged(account, "2023-09-14")[0] == "destroy_or_separate"
    assert judged(account, "2023-01-02", purpose_ended="2022-12-31") == (
        "destroy",
        "2023-01-01",
        ["inactive_account", "civil_period", "purpose_achieved"],
    )
    assert judged(account, "2023-09-15") == ("may_retain", None, [])


def test_a_lapsed_account_whose_records_another_law_keeps_is_stored_apart() -> None:
    held = {"service_account": "2021-01-01", "contract": "2021-01-01"}
    assert judged(held, "2022-06-01") == (
        "retain",
        "2026-01-01",
        ["ecommerce_contract", "inactive_account", "civil_period", "separate_storage"],
    )


def test_a_purpose_ends_with_no_other_law_to_keep_the_data() -> None:
    assert judged({}, "2026-12-10", purpose_ended="2026-12-09") == (
        "destroy",
        "2026-12-09",
        ["purpose_achieved"],
    )
    assert judged({}, "2026-12-10", purpose_ended="2026-12-10") == ("may_retain", None, [])
    assert judged({}, "2026-12-10") == ("may_retain", None, [])


def test_a_late_purpose_end_sets_the_last_day() -> None:
    assert judged({"advertising": "2025-01-01"}, "2026-12-10", purpose_ended="2026-01-05")[:2] == (
        "destroy",
        "2026-01-05",
    )


def test_the_result_keeps_its_inputs_and_sources() -> None:
    result = retention.evaluate(
        {"contract": date(2021, 3, 15)}, datetime(2026, 12, 10, 9), purpose_ended=date(2021, 3, 20)
    )
    assert result.starts == {"contract": date(2021, 3, 15)}
    assert (result.on, result.purpose_ended, result.obligation) == (
        date(2026, 12, 10),
        date(2021, 3, 20),
        Obligation.DESTROY,
    )
    assert result.sources == (
        "전자상거래법 제6조제1항·제3항, 같은 법 시행령 제6조제1항제2호",
        "민법 제155조, 제157조, 제160조",
        "개인정보 보호법 제21조제1항 본문",
    )


@pytest.mark.parametrize(
    ("starts", "on", "message"),
    [
        ({}, "2020-08-04", "on: rules are recorded from 2020-08-05, not 2020-08-04"),
        ({}, "x" * 40, "on: must be at most 32 characters"),
        ({}, "2026-13-01", "on: '2026-13-01' is not an ISO 8601 date"),
        ({}, 20261210, "on: must be a date or ISO 8601 text"),
        ({}, "9001-01-01", "on: must not be after 9000-12-31"),
        (["contract"], "2026-12-10", "starts: must map record categories to dates"),
        ({"medical": "2026-01-01"}, "2026-12-10", "starts: 'medical' must be one of"),
        ({"contract": "2026-12-11"}, "2026-12-10", r"starts.contract: 2026-12-11 is after on"),
        ({"contract": None}, "2026-12-10", "starts.contract: must be a date"),
    ],
)
def test_unreadable_inputs_are_refused(starts: Any, on: Any, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/privacy/retention.py: {message}"):
        retention.evaluate(starts, on)


def test_too_many_categories_are_refused() -> None:
    starts = {f"c{index}": "2026-01-01" for index in range(retention.MAX_CATEGORIES + 1)}
    with pytest.raises(ValueError, match="starts: must have at most 16 categories"):
        retention.evaluate(starts, "2026-12-10")
    with pytest.raises(ValueError, match="purpose_ended: '' is not an ISO 8601 date"):
        retention.evaluate({}, "2026-12-10", purpose_ended="")


def test_every_rule_cites_an_article_and_has_a_category() -> None:
    assert retention.CATEGORIES == (
        "advertising",
        "contract",
        "payment",
        "complaint",
        "telecom_record",
        "local_call_record",
        "internet_log",
        "tax_book",
        "offshore_tax_book",
        "commercial_book",
        "commercial_slip",
        "service_account",
    )
    for item in (*rules.RULES, rules.COUNTING, rules.PURPOSE, rules.SEPARATION):
        assert "조" in item.source and item.term
    assert {rule.counted_from for rule in rules.RULES} >= {"the user's last use of the service"}


def test_effective_periods_are_inclusive_on_both_ends() -> None:
    window = Effective(date(2020, 8, 5), date(2023, 9, 14))
    assert [window.covers(date(2020, 8, d)) for d in (4, 5)] == [False, True]
    assert [window.covers(date(2023, 9, d)) for d in (14, 15)] == [True, False]
    assert Effective().covers(date(1, 1, 1))


def test_offshore_tax_books_are_kept_seven_years_and_others_five() -> None:
    books = {"tax_book": "2021-03-31", "offshore_tax_book": "2021-03-31"}
    result = retention.evaluate(books, "2026-04-01", purpose_ended="2021-03-31")
    assert (result.obligation, result.until) == (Obligation.RETAIN, date(2028, 3, 31))
    assert result.applied == (
        "tax_records",
        "offshore_tax_records",
        "civil_period",
        "separate_storage",
    )
    assert result.sources[:2] == (
        "국세기본법 제85조의3제2항",
        "국세기본법 제85조의3제2항(역외거래)",
    )


def test_telecom_periods_are_minimums_for_telecommunications_operators() -> None:
    telecom = [r for r in rules.RULES if r.source.startswith("통신비밀보호법")]
    assert [(r.id, r.months) for r in telecom] == [
        ("telecom_record", 12),
        ("local_call_record", 6),
        ("internet_log", 3),
    ]
    for rule in telecom:
        assert rule.term.startswith("전기통신사업자가 보관하는") and rule.term.endswith("이상")
    assert [r.source.rsplit(" ", 1)[-1] for r in telecom] == ["본문", "단서", "제41조제2항제2호"]


def test_ecommerce_rules_cite_the_delegating_paragraph() -> None:
    ecommerce = [r for r in rules.RULES if r.id.startswith("ecommerce_")]
    assert len(ecommerce) == 4
    assert all(r.source.startswith("전자상거래법 제6조제1항·제3항, ") for r in ecommerce)


def test_the_inactive_account_rule_cites_the_former_act_and_allows_separate_storage() -> None:
    (rule,) = [r for r in rules.RULES if r.id == "inactive_account"]
    assert rule.source.startswith(
        "구 개인정보 보호법(2023. 3. 14. 법률 제19234호로 개정되기 전의 것) 제39조의6"
    )
    assert "파기 또는 분리 저장" in rule.term
    assert Obligation.DESTROY_OR_SEPARATE.value == "destroy_or_separate"
