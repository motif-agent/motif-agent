import pytest

from tystio.packs.cn import postal


@pytest.mark.parametrize(
    ("value", "standard"), [("100000", "100000"), (" ５１８０００ ", "518000")]
)
def test_six_digits_are_a_postal_code(value: str, standard: str) -> None:
    checked = postal.validate(value)
    assert (checked.valid, checked.value, checked.reason) == (True, standard, None)


@pytest.mark.parametrize("value", ["10000", "1000000", "100 000", "10000a", "١٠٠٠٠٠", ""])
def test_anything_else_is_not_a_postal_code(value: str) -> None:
    checked = postal.validate(value)
    assert (checked.valid, checked.reason) == (False, "a postal code has 6 digits")


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/cn/postal.py: value: must be a string"):
        postal.validate(100000)  # type: ignore[arg-type]
