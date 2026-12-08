import pytest

from motif.packs.ko import quantity


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("2.5킬로", "2.5", "kg"),
        ("2.5 kg", "2.5", "kg"),
        ("7그램", "7", "g"),
        ("3톤", "3", "t"),
        ("30제곱미터", "30", "m2"),
        ("30㎡", "30", "m2"),
        ("500밀리리터", "500", "mL"),
        ("500ml", "500", "mL"),
        ("1.5 L", "1.5", "L"),
        ("10km", "10", "km"),
        ("5 m", "5", "m"),
        ("삼십 퍼센트", "30", "%"),
        ("20%", "20", "%"),
    ],
)
def test_an_amount_with_a_unit_is_read(text: str, value: str, unit: str) -> None:
    reading = quantity.parse(text)
    assert (str(reading.value), reading.unit, reading.exact) == (value, unit, True)


def test_the_reading_keeps_its_span_and_approximation() -> None:
    reading = quantity.parse(" 약 3톤 ")
    assert (reading.exact, reading.text, reading.start, reading.end) == (False, "약 3톤", 1, 5)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("사과", "ends in no known unit"),
        ("3", "ends in no known unit"),
        ("킬로", "has no number before '킬로'"),
        ("3 cm2", "has no number before 'm2'"),
        ("사과 킬로", "has no number before '킬로'"),
    ],
)
def test_text_without_a_number_and_unit_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ko/quantity.py: text: .*{message}"):
        quantity.parse(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        quantity.parse(3)  # type: ignore[arg-type]
