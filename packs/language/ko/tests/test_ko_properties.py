from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.ko import number

REPRODUCIBLE = settings(derandomize=True, database=None, deadline=None)
WHOLE = st.integers(min_value=0, max_value=10**15)


@REPRODUCIBLE
@given(WHOLE)
def test_digits_with_or_without_commas_read_as_the_same_number(value: int) -> None:
    assert number.parse(str(value)).value == value
    assert number.parse(f"{value:,}").value == value


@REPRODUCIBLE
@given(WHOLE)
def test_full_width_digits_read_like_ascii_digits(value: int) -> None:
    wide = str(value).translate(str.maketrans("0123456789", "０１２３４５６７８９"))
    assert number.parse(wide).value == value


@REPRODUCIBLE
@given(WHOLE, st.sampled_from(["", "약 "]))
def test_a_number_in_running_text_is_found_once_with_its_place(value: int, before: str) -> None:
    text = f"총 {before}{value:,}원입니다"
    [found] = number.extract(text)
    assert found.value == value
    assert text[found.start : found.end] == found.text
