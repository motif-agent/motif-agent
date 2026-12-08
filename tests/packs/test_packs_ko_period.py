import pytest

from motif.packs.ko import period


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("3개월", "P3M"),
        ("1년 2개월", "P1Y2M"),
        ("1년2개월", "P1Y2M"),
        ("2년 6개월 15일", "P2Y6M15D"),
        ("두 달", "P2M"),
        ("석 달", "P3M"),
        ("일 년", "P1Y"),
        ("한 해", "P1Y"),
        ("2주", "P14D"),
        ("1주일", "P7D"),
        ("2주 3일", "P17D"),
        ("10일", "P10D"),
        ("열흘", "P10D"),
        ("보름", "P15D"),
        ("한 달 하루", "P1M1D"),
    ],
)
def test_a_length_of_time_is_read(text: str, iso: str) -> None:
    assert period.parse(text).iso == iso


def test_the_reading_keeps_its_span() -> None:
    reading = period.parse(" 1년 2개월 ")
    assert (reading.years, reading.months, reading.days) == (1, 2, 0)
    assert (reading.text, reading.start, reading.end) == ("1년 2개월", 1, 7)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("3.5개월", "needs whole counts, not '3.5'"),
        ("3개월 3개월", "gives 개월 twice"),
        ("1달 2개월", "gives 개월 twice"),
        ("사과", "is not a length of time"),
        ("", "is not a length of time"),
        ("사과 개월", "has no count in '사과'"),
        ("3개월 남짓", "is not a length of time"),
    ],
)
def test_text_that_is_not_a_length_of_time_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ko/period.py: text: .*{message}"):
        period.parse(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        period.parse(3)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "iso"),
    [("십일개월", "P11M"), ("이십일 년", "P21Y"), ("삼십일일", "P31D"), ("삼 년 일 개월", "P3Y1M")],
)
def test_counts_with_the_digit_il_are_read_before_their_unit(text: str, iso: str) -> None:
    assert period.parse(text).iso == iso


def test_overlong_text_is_refused() -> None:
    with pytest.raises(ValueError, match="longer than 100 characters"):
        period.parse("일" * 101)


def test_a_unit_given_twice_or_trailing_text_is_explained() -> None:
    with pytest.raises(ValueError, match="gives 년 twice"):
        period.parse("1년 2년")
    with pytest.raises(ValueError, match="gives 일 twice"):
        period.parse("하루 이틀")
    with pytest.raises(ValueError, match="is not a length of time"):
        period.parse("3년 그리고")
