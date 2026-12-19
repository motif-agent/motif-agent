from datetime import date

import pytest

from tystio.agent.blocks import date as dates
from tystio.agent.sdk.testing import running
from tystio.packs import ja

TODAY = date(2026, 12, 10)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("今日", date(2026, 12, 10)),
        ("本日", date(2026, 12, 10)),
        ("明日", date(2026, 12, 11)),
        ("あした", date(2026, 12, 11)),
        ("明後日", date(2026, 12, 12)),
        ("しあさって", date(2026, 12, 13)),
        ("昨日", date(2026, 12, 9)),
        ("一昨日", date(2026, 12, 8)),
        ("さきおととい", date(2026, 12, 7)),
        ("明日。", date(2026, 12, 11)),
        ("3日後", date(2026, 12, 13)),
        ("三日前", date(2026, 12, 7)),
        ("2週間後", date(2026, 12, 24)),
        ("1ヶ月後", date(2027, 1, 10)),
        ("3か月前", date(2026, 9, 10)),
        ("1年後", date(2027, 12, 10)),
        ("来週金曜日", date(2026, 12, 18)),
        ("来週の金曜", date(2026, 12, 18)),
        ("今週月曜日", date(2026, 12, 7)),
        ("先週の土曜日", date(2026, 12, 5)),
        ("再来週水曜", date(2026, 12, 23)),
        ("来月5日", date(2027, 1, 5)),
        ("来月の5日", date(2027, 1, 5)),
        ("来月末", date(2027, 1, 31)),
        ("先月末", date(2026, 11, 30)),
        ("月末", date(2026, 12, 31)),
        ("3月5日", date(2026, 3, 5)),
        ("来年3月5日", date(2027, 3, 5)),
        ("去年3月5日", date(2025, 3, 5)),
        ("2027年3月5日", date(2027, 3, 5)),
        ("十二月二十五日", date(2026, 12, 25)),
        ("二〇二六年十二月二十五日", date(2026, 12, 25)),
        ("２０２６年１２月２５日", date(2026, 12, 25)),
        ("2026-12-25", date(2026, 12, 25)),
        ("2026/12/25", date(2026, 12, 25)),
        ("2026.12.25", date(2026, 12, 25)),
        ("令和6年4月1日", date(2024, 4, 1)),
        ("令和元年5月1日", date(2019, 5, 1)),
        ("令和 6 年 4 月 1 日", date(2024, 4, 1)),
        ("㋿6年4月1日", date(2024, 4, 1)),
        ("平成31年4月30日", date(2019, 4, 30)),
        ("平成元年1月8日", date(1989, 1, 8)),
        ("㍻元年1月8日", date(1989, 1, 8)),
        ("昭和64年1月7日", date(1989, 1, 7)),
        ("昭和元年12月25日", date(1926, 12, 25)),
        ("大正元年7月30日", date(1912, 7, 30)),
        ("明治6年1月1日", date(1873, 1, 1)),
        ("明治四十五年七月二十九日", date(1912, 7, 29)),
        ("R6.4.1", date(2024, 4, 1)),
        ("H31/4/30", date(2019, 4, 30)),
        ("S64-1-7", date(1989, 1, 7)),
    ],
)
def test_japanese_expressions_resolve(expression: str, expected: date) -> None:
    assert ja.date.resolve(expression, TODAY) == expected


def test_a_month_later_stops_at_the_end_of_a_shorter_month() -> None:
    assert ja.date.resolve("1ヶ月後", date(2026, 1, 31)) == date(2026, 2, 28)


@pytest.mark.parametrize(
    "expression",
    [
        "金曜日",
        "来週日曜日",
        "来週末",
        "3日以内",
        "約3日後",
        "3日後くらい",
        "3月5日から7日",
        "2月30日",
        "平成31年5月1日",
        "令和元年4月30日",
        "昭和64年1月8日",
        "明治5年1月1日",
        "R0.4.1",
        "X6.4.1",
        "1.5日後",
        "某日",
        "2026/12-25",
        "十三月一日",
    ],
)
def test_ambiguous_unknown_or_missing_dates_are_left_to_the_model(expression: str) -> None:
    assert ja.date.resolve(expression, TODAY) is None


def test_on_a_sunday_the_week_itself_is_unclear_and_left_to_the_model() -> None:
    sunday = date(2026, 12, 13)
    assert ja.date.resolve("来週金曜日", sunday) is None
    assert ja.date.resolve("来週金曜日", date(2026, 12, 14)) == date(2026, 12, 25)


async def test_the_japanese_profile_gives_the_blocks_these_rules() -> None:
    assert ja.profile.settings == {"date.rules", "normalize.steps"}
    async with running(profile=ja.profile) as ctx:
        resolved = await dates.resolve(ctx, "来週金曜日", today=TODAY)
    assert resolved.value == date(2026, 12, 18)
