from datetime import date

import pytest

from tystio.agent.blocks import date as dates
from tystio.agent.sdk.testing import running
from tystio.packs import en

TODAY = date(2026, 11, 29)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("tomorrow", date(2026, 11, 30)),
        ("The day after tomorrow.", date(2026, 12, 1)),
        ("the day before yesterday", date(2026, 11, 27)),
        ("on 2026-12-25", date(2026, 12, 25)),
        ("２０２６-０３-０５", date(2026, 3, 5)),
        ("in ３ days", date(2026, 12, 2)),
        ("in 3 days", date(2026, 12, 2)),
        ("in two weeks", date(2026, 12, 13)),
        ("in a month", date(2026, 12, 29)),
        ("3 days ago", date(2026, 11, 26)),
        ("twenty-five days from now", date(2026, 12, 24)),
        ("one year ago", date(2025, 11, 29)),
        ("Friday this week", date(2026, 11, 27)),
        ("Sept 5", date(2026, 9, 5)),
        ("sept. 5th, 2027", date(2027, 9, 5)),
        ("5 Sept 2026", date(2026, 9, 5)),
        ("in a fortnight", date(2026, 12, 13)),
        ("in two fortnights", date(2026, 12, 27)),
        ("in 1,000 days", date(2029, 8, 25)),
        ("end of month", date(2026, 11, 30)),
        ("the end of month", date(2026, 11, 30)),
        ("Friday next week", date(2026, 12, 4)),
        ("next week Friday", date(2026, 12, 4)),
        ("last week, Monday", date(2026, 11, 16)),
        ("March 5", date(2026, 3, 5)),
        ("Mar. 5th, 2027", date(2027, 3, 5)),
        ("5 March 2026", date(2026, 3, 5)),
        ("the 5th of march", date(2026, 3, 5)),
        ("end of next month", date(2026, 12, 31)),
        ("the end of the month", date(2026, 11, 30)),
        ("end of last month", date(2026, 10, 31)),
    ],
)
def test_english_expressions_resolve(expression: str, expected: date) -> None:
    assert en.date.resolve(expression, TODAY) == expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 2), date(2026, 12, 4)),
        (date(2026, 12, 4), date(2026, 12, 4)),
        (date(2026, 12, 6), None),
        (date(2026, 11, 29), None),
    ],
)
def test_this_weekday_is_never_in_the_past(today: date, expected: date | None) -> None:
    assert en.date.resolve("this Friday", today) == expected


def test_a_month_later_stops_at_the_end_of_a_shorter_month() -> None:
    assert en.date.resolve("in a month", date(2026, 1, 31)) == date(2026, 2, 28)


@pytest.mark.parametrize(
    "expression",
    [
        "next Friday",
        "last Friday",
        "until Friday",
        "3/5",
        "February 30",
        "in minus two days",
        "in 1.5 days",
        "in many days",
        "in about three weeks",
        "about three weeks ago",
        "in three weeks or so",
        "tomorrow and today",
        "sometime",
    ],
)
def test_ambiguous_or_unknown_expressions_are_left_to_the_model(expression: str) -> None:
    assert en.date.resolve(expression, TODAY) is None


async def test_the_english_profile_gives_the_block_these_rules() -> None:
    assert en.profile.settings == {"date.rules"}
    async with running(profile=en.profile) as ctx:
        resolved = await dates.resolve(ctx, "in two weeks", today=TODAY)
    assert resolved.value == date(2026, 12, 13)
