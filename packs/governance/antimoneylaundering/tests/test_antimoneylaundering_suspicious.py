from datetime import date
from typing import Any

import pytest

from tystio.packs.antimoneylaundering import suspicious
from tystio.packs.antimoneylaundering._rules import Deadline, Effective
from tystio.packs.antimoneylaundering._rules.y2026 import suspicious as rules


@pytest.mark.parametrize(
    ("ground", "source"),
    [
        ("illegal_property", "특정금융정보법 제4조제1항제1호"),
        ("laundering_suspected", "특정금융정보법 제4조제1항제2호"),
        ("investigator_report", "특정금융정보법 제4조제1항제3호"),
    ],
)
def test_each_ground_is_reported_without_delay_whatever_the_amount(
    ground: str, source: str
) -> None:
    result = suspicious.evaluate({ground: "cash split across branches"}, "2026-12-10")
    assert (result.report, result.deadline, result.applied, result.sources) == (
        True,
        Deadline.WITHOUT_DELAY,
        (ground,),
        (source,),
    )
    assert result.grounds == {ground: "cash split across branches"}


def test_several_grounds_are_kept_in_table_order() -> None:
    result = suspicious.evaluate(
        {"investigator_report": "reported on 12-09", "illegal_property": "stolen funds"},
        date(2026, 12, 10),
    )
    assert result.applied == ("illegal_property", "investigator_report")


def test_no_grounds_means_nothing_to_report() -> None:
    result = suspicious.evaluate({}, "2026-12-10")
    assert (result.report, result.deadline, result.applied) == (False, None, ())
    assert result.on == date(2026, 12, 10)


@pytest.mark.parametrize(
    ("grounds", "on", "message"),
    [
        ({}, "2019-06-30", "on: rules are recorded from 2019-07-01"),
        (["illegal_property"], "2026-12-10", "grounds: must map ground ids to reasons"),
        ({"large_amount": "x"}, "2026-12-10", "grounds: 'large_amount' must be one of"),
        ({"illegal_property": " "}, "2026-12-10", "grounds.illegal_property: must state"),
        ({"illegal_property": 1}, "2026-12-10", "grounds.illegal_property: must state"),
        ({"illegal_property": "x" * 2001}, "2026-12-10", "grounds.illegal_property: must be at"),
    ],
)
def test_unreadable_grounds_are_refused(grounds: Any, on: str, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/antimoneylaundering/suspicious.py: {message}"):
        suspicious.evaluate(grounds, on)


def test_a_ground_out_of_force_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    ended = rules.RULES[0].__class__(
        id="illegal_property",
        term=rules.RULES[0].term,
        source=rules.RULES[0].source,
        effective=Effective(end=date(2025, 12, 31)),
        deadline=Deadline.WITHOUT_DELAY,
    )
    monkeypatch.setattr(rules, "RULES", (ended, *rules.RULES[1:]))
    with pytest.raises(ValueError, match="'illegal_property' must be one of"):
        suspicious.evaluate({"illegal_property": "x"}, "2026-12-10")
    assert suspicious.evaluate({"illegal_property": "x"}, "2025-12-31").report


def test_the_grounds_follow_the_rule_table() -> None:
    assert suspicious.GROUNDS == ("illegal_property", "laundering_suspected", "investigator_report")
    assert all(rule.term for rule in rules.RULES)
