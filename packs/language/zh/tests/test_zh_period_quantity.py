import pytest

from motif.agent.contracts import ParsedNumber, ParsedPeriod, ParsedQuantity
from motif.agent.core.values import json_value
from motif.packs.zh import number, pack, period, quantity


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("三个月", "P3M"),
        ("3個月", "P3M"),
        ("一年两个月", "P1Y2M"),
        ("两周", "P14D"),
        ("3个星期", "P21D"),
        ("10天", "P10D"),
        ("30日", "P30D"),
        ("一年半", "P1Y6M"),
        ("半年", "P6M"),
        ("两年三个月十天", "P2Y3M10D"),
        ("两个礼拜", "P14D"),
        ("一個禮拜", "P7D"),
        ("三礼拜", "P21D"),
        ("一个半月", "P1M15D"),
        ("两个半月", "P2M15D"),
        ("半个月", "P15D"),
        ("一年零三个月", "P1Y3M"),
        ("一年零三天", "P1Y3D"),
        ("一年 两个月", "P1Y2M"),
        ("一年半零十天", "P1Y6M10D"),
        ("三年半个月", "P3Y15D"),
        (" 两周 ", "P14D"),
    ],
)
def test_a_length_of_time_is_read(text: str, iso: str) -> None:
    assert period.parse(text).iso == iso


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("三月", "is not a length of time"),
        ("", "is not a length of time"),
        ("3个月3个月", "gives 月 twice"),
        ("两天半", "has a half that is not a year"),
        ("一年半三个月", "gives 月 twice"),
        ("一年半半年", "gives 月 twice"),
        ("1.5年", "needs whole counts"),
        ("苹果天", "has no count in '苹果'"),
        ("半年一年", "gives 年 twice"),
        ("一年半年", "gives 年 twice"),
        ("半天", "has half a day"),
        ("两天半天", "has half a day"),
        ("半个月三天", "gives 天 twice"),
        ("一个半月十天", "gives 天 twice"),
        ("三个月半个月", "gives 月 twice"),
        ("零三个月", "has no count in '零三'"),
        ("三个月x", "is not a length of time"),
        ("三半年", "has a number before 半年"),
    ],
)
def test_text_that_is_not_a_length_of_time_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/zh/period.py: text: .*{message}"):
        period.parse(text)


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("2.5公斤", "2.5", "kg"),
        ("3千克", "3", "kg"),
        ("500克", "500", "g"),
        ("3吨", "3", "t"),
        ("十公里", "10", "km"),
        ("3平方公里", "3", "km2"),
        ("30平方米", "30", "m2"),
        ("30平米", "30", "m2"),
        ("5米", "5", "m"),
        ("500毫升", "500", "mL"),
        ("2升", "2", "L"),
        ("百分之三十", "30", "%"),
        ("20％", "20", "%"),
        ("百分之三点五", "3.5", "%"),
        ("5m²", "5", "m2"),
        ("5km²", "5", "km2"),
        ("5 l", "5", "L"),
        ("5KG", "5", "kg"),
        ("5Kg", "5", "kg"),
        ("5㎏", "5", "kg"),
        ("5㎞", "5", "km"),
        ("10公分", "10", "cm"),
        ("5mL", "5", "mL"),
        ("5KM", "5", "km"),
    ],
)
def test_an_amount_with_a_unit_is_read(text: str, value: str, unit: str) -> None:
    reading = quantity.parse(text)
    assert (str(reading.value), reading.unit) == (value, unit)


@pytest.mark.parametrize("text", ["5公斤左右", "约5公斤", "5公斤上下", "三十多公斤"])
def test_words_of_approximation_around_a_quantity_make_it_inexact(text: str) -> None:
    assert quantity.parse(text).exact is False


def test_a_quantity_keeps_its_span_and_approximation() -> None:
    reading = quantity.parse(" 约3吨 ")
    assert (reading.exact, reading.text, reading.start, reading.end) == (False, "约3吨", 1, 4)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("苹果", "ends in no known unit"),
        ("三斤", "ends in no known unit"),
        ("百分之", "has no number in ''"),
        ("3 cm2", "has no number before 'm2'"),
        ("左右", "ends in no known unit"),
        ("5M", "ends in no known unit"),
        ("5Mm", "has no number before 'm'"),
        ("5MM", "ends in no known unit"),
        ("5Mg", "has no number before 'g'"),
        ("5MG", "ends in no known unit"),
        ("5ML", "has no number before 'L'"),
    ],
)
def test_text_without_a_number_and_unit_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/zh/quantity.py: text: .*{message}"):
        quantity.parse(text)


def test_only_text_is_read() -> None:
    for function in (period.parse, quantity.parse):
        with pytest.raises(ValueError, match=r"text: must be a string"):
            function(3)  # type: ignore[arg-type]


def test_the_pack_declares_its_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.languages) == ("zh", "language", ("zh",))
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "zh.number.parse",
        "zh.number.extract",
        "zh.period.parse",
        "zh.quantity.parse",
    }


async def test_the_tools_return_json_ready_values() -> None:
    from motif.packs.zh import _tools

    assert (await _tools.parse_number("三亿"))["value"] == "300000000"
    assert [item["value"] for item in await _tools.extract_numbers("150万元")] == ["1500000"]
    assert (await _tools.parse_period("三个月"))["value"] == "P3M"
    assert (await _tools.parse_quantity("2.5公斤"))["unit"] == "kg"


def test_chinese_numbers_periods_and_quantities_fill_the_shared_contracts() -> None:
    for text in ("叁亿伍仟万", "3.5亿"):
        reading = number.parse(text)
        assert isinstance(reading, ParsedNumber)
        assert json_value(reading)["value"] == "350000000"
    period_read = period.parse("一年两个月")
    amount = quantity.parse("2.5公斤")
    assert isinstance(period_read, ParsedPeriod) and period_read.iso == "P1Y2M"
    assert isinstance(amount, ParsedQuantity)
    assert (str(amount.value), amount.unit) == ("2.5", "kg")


@pytest.mark.parametrize("text", ["约一年", "三十余天", "近两年", "大约三个月"])
def test_an_approximate_count_is_not_a_length_of_time(text: str) -> None:
    with pytest.raises(ValueError, match=r"^packs/zh/period.py: text: .* needs an exact count"):
        period.parse(text)
