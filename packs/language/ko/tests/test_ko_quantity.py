import pytest

from tystio.packs.ko import quantity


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


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("3제곱킬로미터", "3", "km2"),
        ("3km2", "3", "km2"),
        ("3㎢", "3", "km2"),
        ("3km²", "3", "km2"),
        ("2㎏", "2", "kg"),
        ("2KG", "2", "kg"),
        ("2Kg", "2", "kg"),
        ("5㎞", "5", "km"),
        ("5KM", "5", "km"),
        ("5㎝", "5", "cm"),
        ("5CM", "5", "cm"),
        ("5㎜", "5", "mm"),
        ("5mm", "5", "mm"),
        ("5Km", "5", "km"),
        ("500㎖", "500", "mL"),
        ("500mL", "500", "mL"),
        ("5KM2", "5", "km2"),
        ("2ℓ", "2", "L"),
        ("30㎡", "30", "m2"),
        ("30m²", "30", "m2"),
    ],
)
def test_square_kilometres_compatibility_symbols_and_upper_case_are_read(
    text: str, value: str, unit: str
) -> None:
    reading = quantity.parse(text)
    assert (str(reading.value), reading.unit) == (value, unit)
    assert reading.text == text


@pytest.mark.parametrize("text", ["5M", "5G"])
def test_single_letter_units_keep_their_case(text: str) -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/quantity.py: text: .*ends in no known unit"):
        quantity.parse(text)


def test_long_numbers_before_a_unit_are_refused_with_the_module_prefix() -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/quantity.py: text: .*has no number"):
        quantity.parse("1" * 50 + "kg")


def test_quantity_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        quantity.UNITS["kg"] = "g"  # type: ignore[index]


@pytest.mark.parametrize("text", ["5Mm", "5MM", "5Mg", "5MG", "500ML", "500Ml", "5mM"])
def test_milli_symbols_keep_their_case_because_capital_m_is_mega(text: str) -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/quantity.py: text: '[^']*' (ends|has no)"):
        quantity.parse(text)
