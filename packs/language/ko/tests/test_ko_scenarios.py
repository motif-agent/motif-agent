from datetime import date
from typing import Any

from motif.agent.blocks import date as dates
from motif.agent.blocks import json_value, normalize, template
from motif.agent.blocks.date import DateVerifier
from motif.agent.contracts import ParsedNumber, ParsedPeriod, ParsedQuantity
from motif.agent.sdk import ReleaseDecision, Runtime, agent
from motif.agent.sdk.testing import running
from motif.packs import ko

TODAY = date(2026, 11, 30)
REPLY = "${name}님, ${date}까지 연락드리겠습니다."


def test_the_korean_profile_sets_the_date_rules_and_the_normalize_steps() -> None:
    assert ko.profile.name == "ko"
    assert ko.profile.settings == {"date.rules", "normalize.steps"}


async def test_a_runtime_with_the_korean_profile_reads_korean_without_arguments() -> None:
    async with running(profile=ko.profile) as ctx:
        tomorrow = await dates.resolve(ctx, "내일", today=TODAY)
        cleaned = await normalize.normalize(ctx, " ＡㅋＢ ")
    assert tomorrow.value == date(2026, 12, 1)
    assert cleaned == "AㅋB"


async def test_without_the_profile_korean_dates_are_left_to_arguments() -> None:
    async with running() as ctx:
        unread = await dates.resolve(ctx, "내일", today=TODAY)
        read = await dates.resolve(ctx, "내일", today=TODAY, rules=ko.date.resolve)
    assert unread.value is None
    assert read.value == date(2026, 12, 1)


async def test_a_korean_support_reply_is_normalized_dated_and_released() -> None:
    @agent(requires=["reply.date"])
    async def reply(ctx: Any, name: str, when: str) -> Any:
        cleaned = await normalize.normalize(ctx, name, steps=ko.text.STEPS)
        due = await dates.resolve(ctx, when, today=TODAY, rules=ko.date.resolve)
        text = await template.render(ctx, REPLY, {"name": cleaned, **json_value(due)})
        return await ctx.release({"text": text, **json_value(due)})

    runtime = Runtime.development(
        agents=[reply], verifiers=[DateVerifier("reply.date", earliest=TODAY)]
    )
    async with runtime.run("reply") as ctx:
        released = await reply(ctx, "\u3000김민수\x07 ", "다음 주 월요일")
        month_end = await dates.resolve(
            ctx, "월말까지는 아니고 월말", today=TODAY, rules=ko.date.resolve
        )
    assert released.decision is ReleaseDecision.RELEASE
    assert released.value["text"] == "김민수님, 2026-12-07까지 연락드리겠습니다."
    assert month_end.value is None


def test_korean_numbers_periods_and_quantities_fill_the_shared_contracts() -> None:
    for text in ("삼억 오천만", "3억 5천만"):
        reading = ko.number.parse(text)
        assert isinstance(reading, ParsedNumber)
        assert json_value(reading)["value"] == "350000000"
    period = ko.period.parse("1년 2개월")
    amount = ko.quantity.parse("2.5킬로")
    assert isinstance(period, ParsedPeriod) and period.iso == "P1Y2M"
    assert isinstance(amount, ParsedQuantity)
    assert (str(amount.value), amount.unit) == ("2.5", "kg")
