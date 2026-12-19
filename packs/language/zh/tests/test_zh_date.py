from datetime import date

import pytest

from tystio.agent.blocks import date as dates
from tystio.agent.sdk.testing import running
from tystio.packs import zh

TODAY = date(2026, 11, 29)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("明天", date(2026, 11, 30)),
        ("大后天", date(2026, 12, 2)),
        ("前天", date(2026, 11, 27)),
        ("明天。", date(2026, 11, 30)),
        ("三天后", date(2026, 12, 2)),
        ("3天前", date(2026, 11, 26)),
        ("两周后", date(2026, 12, 13)),
        ("两个星期之后", date(2026, 12, 13)),
        ("一个月后", date(2026, 12, 29)),
        ("一年前", date(2025, 11, 29)),
        ("下周五", date(2026, 12, 4)),
        ("下个星期五", date(2026, 12, 4)),
        ("本周一", date(2026, 11, 23)),
        ("上礼拜天", date(2026, 11, 22)),
        ("這週日", date(2026, 11, 29)),
        ("3月5日", date(2026, 3, 5)),
        ("2027年3月5号", date(2027, 3, 5)),
        ("３月５日", date(2026, 3, 5)),
        ("下个月5号", date(2026, 12, 5)),
        ("下月底", date(2026, 12, 31)),
        ("月底", date(2026, 11, 30)),
        ("上个月末", date(2026, 10, 31)),
        ("2026-12-25", date(2026, 12, 25)),
        ("2026/12/25", date(2026, 12, 25)),
        ("2026.12.25", date(2026, 12, 25)),
        ("2026/1/5", date(2026, 1, 5)),
        ("十二月二十五日", date(2026, 12, 25)),
        ("二〇二六年十二月二十五日", date(2026, 12, 25)),
        ("二零二七年三月五号", date(2027, 3, 5)),
        ("2027年十月一日", date(2027, 10, 1)),
        ("两个礼拜后", date(2026, 12, 13)),
        ("一個禮拜前", date(2026, 11, 22)),
    ],
)
def test_chinese_expressions_resolve(expression: str, expected: date) -> None:
    assert zh.date.resolve(expression, TODAY) == expected


def test_a_month_later_stops_at_the_end_of_a_shorter_month() -> None:
    assert zh.date.resolve("一个月后", date(2026, 1, 31)) == date(2026, 2, 28)


@pytest.mark.parametrize(
    "expression",
    [
        "下周五之前",
        "星期五",
        "3月5日到7日",
        "2月30日",
        "1.5天后",
        "十十天后",
        "某天",
        "2026/12-25",
        "十三月一日",
        "二〇二六二年一月一日",
        "大约三周后",
        "三周左右后",
        "约三周后",
        "三周多后",
    ],
)
def test_ambiguous_or_unknown_expressions_are_left_to_the_model(expression: str) -> None:
    assert zh.date.resolve(expression, TODAY) is None


async def test_the_chinese_profile_gives_the_block_these_rules() -> None:
    assert zh.profile.settings == {"date.rules"}
    async with running(profile=zh.profile) as ctx:
        resolved = await dates.resolve(ctx, "下周五", today=TODAY)
    assert resolved.value == date(2026, 12, 4)
