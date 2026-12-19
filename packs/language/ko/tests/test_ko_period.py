import pytest

from tystio.packs.ko import period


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
    with pytest.raises(ValueError, match="longer than 256 characters"):
        period.parse("일" * 257)


def test_a_unit_given_twice_or_trailing_text_is_explained() -> None:
    with pytest.raises(ValueError, match="gives 년 twice"):
        period.parse("1년 2년")
    with pytest.raises(ValueError, match="gives 일 twice"):
        period.parse("하루 이틀")
    with pytest.raises(ValueError, match="is not a length of time"):
        period.parse("3년 그리고")


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("반년", "P6M"),
        ("1년 반", "P1Y6M"),
        ("1년반", "P1Y6M"),
        ("6개월 반", "P6M15D"),
        ("두 달 반", "P2M15D"),
        ("3년간", "P3Y"),
        ("2개월 동안", "P2M"),
        ("2개월동안", "P2M"),
        ("열흘간", "P10D"),
        ("1년 반 동안", "P1Y6M"),
    ],
)
def test_halves_and_duration_endings_are_read(text: str, iso: str) -> None:
    assert period.parse(text).iso == iso


def test_a_duration_ending_stays_in_the_span() -> None:
    reading = period.parse(" 3년간 ")
    assert (reading.text, reading.start, reading.end) == ("3년간", 1, 4)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("0일", "is a zero length of time"),
        ("0년 0개월", "is a zero length of time"),
        ("2주 반", "is not a length of time"),
        ("하루 반", "is not a length of time"),
        ("간", "is not a length of time"),
        ("동안", "is not a length of time"),
        ("약 3개월", "needs an exact count, not '약 3'"),
        ("10여 일", "needs an exact count, not '10여'"),
        ("1년 반 3개월", "gives 개월 twice"),
        ("3개월 1년 반", "gives 개월 twice"),
    ],
)
def test_zero_inexact_and_unsupported_halves_are_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ko/period.py: text: .*{message}"):
        period.parse(text)


def test_period_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        period.UNITS["일"] = ("일", "days", 2)  # type: ignore[index]
