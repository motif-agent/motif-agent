from decimal import Decimal

import pytest

from motif.packs.ko import number


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("삼억 오천만", "350000000"),
        ("3억 5천만", "350000000"),
        ("3억5천만", "350000000"),
        ("1,500만", "15000000"),
        ("35만", "350000"),
        ("3천5백만", "35000000"),
        ("1.5억", "150000000"),
        ("천이백", "1200"),
        ("일천이백", "1200"),
        ("만", "10000"),
        ("십만", "100000"),
        ("이조 삼천억", "2300000000000"),
        ("일경", "10000000000000000"),
        ("천오", "1005"),
        ("영", "0"),
        ("3.25", "3.25"),
        ("-12", "-12"),
        ("마이너스 오", "-5"),
        ("스물다섯", "25"),
        ("스무", "20"),
        ("열", "10"),
        ("하나", "1"),
        ("아흔아홉", "99"),
        ("두", "2"),
    ],
)
def test_a_korean_number_is_read_exactly(text: str, value: str) -> None:
    reading = number.parse(text)
    assert reading.value == Decimal(value)
    assert str(reading.value) == value
    assert reading.exact is True


def test_the_reading_keeps_its_span_and_approximation() -> None:
    reading = number.parse("  약 3억 ")
    assert (str(reading.value), reading.exact) == ("300000000", False)
    assert (reading.text, reading.start, reading.end) == ("약 3억", 2, 6)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("일이", "has two numbers in a row"),
        ("천천히", "repeats or reverses 천"),
        ("삼억 원", "is not a Korean number"),
        ("삼억 원 오", "is not a Korean number"),
        ("이백이백", "repeats or reverses 백"),
        ("만억", "repeats or reverses 억"),
        ("사과", "is not a Korean number"),
        ("", "has no number"),
        ("약", "is not a Korean number"),
    ],
)
def test_text_that_is_not_one_number_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ko/number.py: text: .*{message}"):
        number.parse(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.parse(3)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.extract(None)  # type: ignore[arg-type]


def found(text: str) -> list[tuple[str, str, bool]]:
    return [(item.text, str(item.value), item.exact) for item in number.extract(text)]


def test_numbers_are_found_in_running_text_with_their_positions() -> None:
    text = "보증금 3억 5천만원에 월세 150만 원"
    readings = number.extract(text)
    assert [(item.text, str(item.value)) for item in readings] == [
        ("3억 5천만", "350000000"),
        ("150만", "1500000"),
    ]
    assert all(text[item.start : item.end] == item.text for item in readings)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,500만 이상", [("1,500만", "15000000", True)]),
        ("3억이 넘는다", [("3억", "300000000", True)]),
        ("5천만에 팔았다", [("5천만", "50000000", True)]),
        ("3일 동안", [("3", "3", True)]),
        ("이천 명이 왔다", [("이천", "2000", True)]),
        ("삼억 오천만 원", [("삼억 오천만", "350000000", True)]),
        ("약 2억 원", [("2억", "200000000", False)]),
        ("3억여 원", [("3억", "300000000", False)]),
        ("2천만 원 가량", [("2천만", "20000000", True)]),
        ("3억짜리 집", [("3억", "300000000", True)]),
        ("5만큼만", [("5", "5", True)]),
        ("3억 원 5개", [("3억", "300000000", True), ("5", "5", True)]),
    ],
)
def test_particles_and_counters_end_a_number(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "구조 개선",
        "이천에 갔다",
        "만약 비가 오면",
        "천천히 가자",
        "조사를 했다",
        "이 사람",
        "이천  명",
        "만억 명",
    ],
)
def test_words_that_only_look_like_numbers_are_not_found(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize(
    ("text", "exact"),
    [
        ("계약 3건", True),
        ("예약 5건", True),
        ("요약 2건", True),
        ("약 3건", False),
        ("약3억", False),
    ],
)
def test_only_a_whole_word_of_approximation_makes_a_found_number_inexact(
    text: str, exact: bool
) -> None:
    [found] = number.extract(text)
    assert found.exact is exact
