import pytest

from motif.agent.core.values import json_value
from motif.packs.ja import period, quantity


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("3ヶ月", "P3M"),
        ("3か月", "P3M"),
        ("3カ月間", "P3M"),
        ("三箇月", "P3M"),
        ("1年3ヶ月", "P1Y3M"),
        ("1年と3ヶ月", "P1Y3M"),
        ("1年、3ヶ月", "P1Y3M"),
        ("1年 3ヶ月", "P1Y3M"),
        ("2週間", "P14D"),
        ("2週", "P14D"),
        ("10日", "P10D"),
        ("三日間", "P3D"),
        ("二年", "P2Y"),
        ("2年間", "P2Y"),
        ("1年半", "P1Y6M"),
        ("半年", "P6M"),
        ("1ヶ月半", "P1M15D"),
        ("半月", "P15D"),
        ("2年3ヶ月10日", "P2Y3M10D"),
        ("１年", "P1Y"),
        (" 2週間 ", "P14D"),
    ],
)
def test_a_length_of_time_is_read(text: str, iso: str) -> None:
    assert period.parse(text).iso == iso


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("約1年", "needs an exact count, not '約1'"),
        ("およそ3ヶ月", "needs an exact count"),
        ("1年くらい", "is approximate; give an exact length"),
        ("3日ほど", "is approximate"),
        ("1年余", "is approximate"),
        ("3時間", "has hours; give years, months or days"),
        ("半日", "has half a day"),
        ("2日半", "has a half that is not a year or month"),
        ("2週間半", "has a half that is not a year or month"),
        ("3半年", "has a number before 半年"),
        ("3ヶ月3ヶ月", "gives 月 twice"),
        ("1年半3ヶ月", "gives 月 twice"),
        ("半年1年", "gives 年 twice"),
        ("1.5年", "needs whole counts"),
        ("3月", "is not a length of time"),
        ("", "is not a length of time"),
        ("3日x", "is not a length of time"),
        ("りんご日", "has no count in 'りんご'"),
    ],
)
def test_text_that_is_not_an_exact_length_of_time_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ja/period.py: text: .*{message}"):
        period.parse(text)


def test_a_period_keeps_its_span_and_exports_iso_8601() -> None:
    found = period.parse(" 1年半 ")
    assert json_value(found) == {"value": "P1Y6M", "text": "1年半", "start": 1, "end": 4}


@pytest.mark.parametrize(
    ("text", "value", "unit", "exact"),
    [
        ("2.5キログラム", "2.5", "kg", True),
        ("3kg", "3", "kg", True),
        ("3KG", "3", "kg", True),
        ("3㎏", "3", "kg", True),
        ("2ｷﾛｸﾞﾗﾑ", "2", "kg", True),
        ("500グラム", "500", "g", True),
        ("5ミリグラム", "5", "mg", True),
        ("2トン", "2", "t", True),
        ("十キロメートル", "10", "km", True),
        ("100メートル", "100", "m", True),
        ("3㍍", "3", "m", True),
        ("30センチ", "30", "cm", True),
        ("5ミリメートル", "5", "mm", True),
        ("3平方キロメートル", "3", "km2", True),
        ("30平米", "30", "m2", True),
        ("30㎡", "30", "m2", True),
        ("30m²", "30", "m2", True),
        ("2ヘクタール", "2", "har", True),
        ("2リットル", "2", "L", True),
        ("2ℓ", "2", "L", True),
        ("500ml", "500", "mL", True),
        ("500ミリリットル", "500", "mL", True),
        ("50cc", "50", "cm3", True),
        ("100パーセント", "100", "%", True),
        ("5％", "5", "%", True),
        ("約2メートル", "2", "m", False),
        ("3メートルほど", "3", "m", False),
        ("1万トン前後", "10000", "t", False),
    ],
)
def test_a_quantity_is_read_with_a_ucum_unit(text: str, value: str, unit: str, exact: bool) -> None:
    found = quantity.parse(text)
    assert (str(found.value), found.unit, found.exact) == (value, unit, exact)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("5キロ", "ends in 'キロ', which can mean kilograms or kilometres"),
        ("10㌔", "ends in '㌔', which can mean kilograms or kilometres"),
        ("3ミリ", "can mean millimetres or millilitres"),
        ("3坪", "ends in no known unit"),
        ("キログラム", "has no number before 'キログラム'"),
        ("xkg", "has no number before 'kg'"),
        ("りんごkg", "has no number in 'りんご'"),
    ],
)
def test_text_that_is_not_one_quantity_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ja/quantity.py: text: .*{message}"):
        quantity.parse(text)


def test_a_quantity_keeps_its_span() -> None:
    found = quantity.parse("  2キログラム ")
    assert (found.text, found.start, found.end) == ("2キログラム", 2, 8)
