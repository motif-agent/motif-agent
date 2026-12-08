import pytest

from motif.agent.contracts import ParsedNumber, ParsedPeriod, ParsedQuantity
from motif.packs import en, ko, zh


@pytest.mark.parametrize(
    ("reader", "text"),
    [
        (ko.number.parse, "삼억 오천만"),
        (zh.number.parse, "叁亿伍仟万"),
        (en.number.parse, "three hundred fifty million"),
        (ko.number.parse, "3억 5천만"),
        (zh.number.parse, "3.5亿"),
        (en.number.parse, "350 million"),
    ],
)
def test_one_number_in_three_languages_is_one_value(reader: object, text: str) -> None:
    reading = reader(text)  # type: ignore[operator]
    assert isinstance(reading, ParsedNumber)
    assert reading.to_dict()["value"] == "350000000"


def test_periods_and_quantities_share_their_contracts() -> None:
    periods = [
        ko.period.parse("1년 2개월"),
        zh.period.parse("一年两个月"),
        en.period.parse("1 year, 2 months"),
    ]
    assert all(isinstance(item, ParsedPeriod) for item in periods)
    assert {item.iso for item in periods} == {"P1Y2M"}
    amounts = [
        ko.quantity.parse("2.5킬로"),
        zh.quantity.parse("2.5公斤"),
        en.quantity.parse("2.5 kg"),
    ]
    assert all(isinstance(item, ParsedQuantity) for item in amounts)
    assert {(str(item.value), item.unit) for item in amounts} == {("2.5", "kg")}
