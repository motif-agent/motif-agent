import pytest

from tystio.packs.us import postal


@pytest.mark.parametrize(
    ("value", "standard"),
    [
        ("12345", "12345"),
        ("12345-6789", "12345-6789"),
        ("123456789", "12345-6789"),
        (" 12345 6789 ", "12345-6789"),
        ("１２３４５", "12345"),
    ],
)
def test_five_or_nine_digits_are_a_zip_code(value: str, standard: str) -> None:
    checked = postal.validate(value)
    assert (checked.valid, checked.value, checked.reason) == (True, standard, None)


@pytest.mark.parametrize(
    "value", ["1234", "123456", "12345-678", "12345--6789", "1234a", "١٢٣٤٥", ""]
)
def test_anything_else_is_not_a_zip_code(value: str) -> None:
    checked = postal.validate(value)
    assert (checked.valid, checked.reason) == (
        False,
        "a ZIP Code has 5 digits, or 9 with the ZIP+4 add-on",
    )


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/us/postal.py: value: must be a string"):
        postal.validate(12345)  # type: ignore[arg-type]


def test_a_full_width_hyphen_separates_the_add_on() -> None:
    assert postal.validate("１２３４５－６７８９").value == "12345-6789"
