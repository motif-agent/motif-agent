import time
from decimal import Decimal

import pytest

from motif.packs.ko import _number_sino, number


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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("영업이익은 2조 4천억원으로", [("2조 4천억", "2400000000000", True)]),
        ("100만원으로", [("100만", "1000000", True)]),
        ("5천만원입니다", [("5천만", "50000000", True)]),
        ("1억원대", [("1억", "100000000", True)]),
        ("5만원권", [("5만", "50000", True)]),
        ("3천만원어치", [("3천만", "30000000", True)]),
        ("3억원밖에", [("3억", "300000000", True)]),
        ("1억원보다", [("1억", "100000000", True)]),
        ("직원 3만명으로", [("3만", "30000", True)]),
        ("1억원에서 2억원으로", [("1억", "100000000", True), ("2억", "200000000", True)]),
        ("3천만으로", [("3천만", "30000000", True)]),
        ("3억만 있으면", [("3억", "300000000", True)]),
        ("3사가 합의", [("3", "3", True)]),
        ("1 2 3", [("1", "1", True), ("2", "2", True), ("3", "3", True)]),
    ],
)
def test_a_counter_ends_a_number_whatever_follows_it(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "제3조에 따라",
        "제 3조에 따라",
        "구조대가 도착했다",
        "구조원이",
        "만원 버스",
        "천대를 받았다",
    ],
)
def test_article_numbers_and_words_with_number_syllables_are_not_found(text: str) -> None:
    assert found(text) == []


def test_a_word_ending_in_je_is_not_an_article_marker() -> None:
    assert found("문제3조원") == [("3조", "3000000000000", True)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("-5%", [("-5", "-5", True)]),
        ("기온 −3도", [("−3", "-3", True)]),
        ("마이너스 5억", [("마이너스 5억", "-500000000", True)]),
        ("마이너스5", [("마이너스5", "-5", True)]),
        ("약 -2억 원", [("-2억", "-200000000", False)]),
        ("2024-03-05", [("2024", "2024", True), ("03", "3", True), ("05", "5", True)]),
        ("a-5", [("5", "5", True)]),
        ("1.-5", [("1", "1", True), ("5", "5", True)]),
        ("노마이너스 5", [("5", "5", True)]),
    ],
)
def test_a_sign_right_before_a_found_number_is_kept(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("300여", "300"),
        ("3만여", "30000"),
        ("100만 정도", "1000000"),
        ("100만정도", "1000000"),
        ("2천만가량", "20000000"),
        ("오십여", "50"),
        ("약 300여", "300"),
    ],
)
def test_parse_reads_an_approximation_after_the_number_as_inexact(text: str, value: str) -> None:
    reading = number.parse(text)
    assert (str(reading.value), reading.exact) == (value, False)


@pytest.mark.parametrize("text", ["300 여", "2천만 가량", "여"])
def test_parse_refuses_a_detached_suffix_approximation(text: str) -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/number.py: text: "):
        number.parse(text)


def test_long_numbers_are_read_with_enough_precision() -> None:
    assert str(number.parse("1" * 40).value) == "1" * 40
    assert str(number.parse("9" * 40 + "경").value) == "9" * 40 + "0" * 16
    assert str(number.parse("1." + "1" * 38).value) == "1." + "1" * 38
    assert [str(item.value) for item in number.extract("총 " + "1" * 40 + "원")] == ["1" * 40]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("1" * 41, "has a number longer than 40 digits"),
        ("1" * 257, "longer than 256 characters"),
    ],
)
def test_absurdly_long_numbers_are_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ko/number.py: text: .*{message}"):
        number.parse(text)


def test_extract_skips_absurdly_long_numbers() -> None:
    assert found("1" * 41 + "원과 3개") == [("3", "3", True)]
    assert found("1" * 41) == []


@pytest.mark.parametrize(
    "text",
    [
        "삼" * 200_000,
        "12345 " * 33_334,
        "1" * 200_000,
        "3억" * 100_000,
        "약 " * 100_000,
        "-" * 200_000 + "5",
        "열 " * 100_000,
        "1,0" * 100_000,
        "만 " * 100_000,
        "일십백천만" * 40_000,
        "제" * 200_000 + "3",
        "1조 2천억 3만 " * 20_000,
    ],
)
def test_extract_is_fast_on_long_adversarial_input(text: str) -> None:
    started = time.perf_counter()
    number.extract(text)
    assert time.perf_counter() - started < 10


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("사과 다섯 개", [("다섯", "5", True)]),
        ("두 명이 왔다", [("두", "2", True)]),
        ("열 명", [("열", "10", True)]),
        ("스무 살", [("스무", "20", True)]),
        ("스물다섯 살", [("스물다섯", "25", True)]),
        ("스물 다섯 명", [("스물 다섯", "25", True)]),
        ("다섯개", [("다섯", "5", True)]),
        ("약 다섯 명", [("다섯", "5", False)]),
        ("다섯 명 정도", [("다섯", "5", False)]),
        ("백여 명", [("백", "100", False)]),
        ("천여 명", [("천", "1000", False)]),
        ("오십여 명", [("오십", "50", False)]),
        ("천 명", [("천", "1000", True)]),
        ("100만 원 정도", [("100만", "1000000", False)]),
        ("50만원 안팎", [("50만", "500000", False)]),
        ("100만원가량", [("100만", "1000000", False)]),
        ("100만 정도", [("100만", "1000000", False)]),
        ("3억 원 5개", [("3억", "300000000", True), ("5", "5", True)]),
    ],
)
def test_native_numbers_and_approximations_around_counters_are_found(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    "text",
    ["다섯", "두 번째", "세대 갈등", "한대 맞았다", "열심히", "네 말이 맞아", "열대가"],
)
def test_native_numbers_need_a_counter_that_ends_the_word(text: str) -> None:
    assert found(text) == []


def test_native_and_sino_numbers_found_together_keep_their_order() -> None:
    assert found("두 명이 3만원씩") == [("두", "2", True), ("3만", "30000", True)]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("서른 셋", "33"),
        ("스물 하나", "21"),
        ("영점오", "0.5"),
        ("삼점일사", "3.14"),
        ("십이점공오", "12.05"),
        ("마이너스 영점오", "-0.5"),
    ],
)
def test_parse_reads_spaced_native_numbers_and_spoken_decimals(text: str, value: str) -> None:
    assert str(number.parse(text).value) == value


@pytest.mark.parametrize("text", ["점오", "삼점", "삼점오점일", "삼점십", "서른  셋", "1.5점오"])
def test_parse_refuses_malformed_spoken_decimals(text: str) -> None:
    with pytest.raises(ValueError, match=r"^packs/ko/number.py: text: "):
        number.parse(text)


def test_number_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        _number_sino.DIGITS["십"] = 10  # type: ignore[index]


def test_the_longest_grammatical_number_is_found_whole() -> None:
    text = "1천2백3십4경5천6백7십8조9천8백7십6억5천4백3십2만1천2백3십4원"
    [reading] = number.extract(text)
    assert str(reading.value) == "12345678987654321234"
    assert reading.text == text[:-1]


def test_full_width_digits_are_read_and_other_scripts_are_refused() -> None:
    assert number.parse("３억").value == Decimal("300000000")
    [found] = number.extract("가격 １,５００만 원")
    assert (found.value, found.start, found.end) == (Decimal("15000000"), 3, 9)
    with pytest.raises(
        ValueError, match=r"^packs/ko/number.py: text: '٣억' is not a Korean number$"
    ):
        number.parse("٣억")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("월세 50만 3개월 선납", [("50만", "500000"), ("3", "3")]),
        ("보증금 1억 12개월", [("1억", "100000000"), ("12", "12")]),
        ("연봉 5천만 3년 계약", [("5천만", "50000000"), ("3", "3")]),
        ("3억 2명", [("3억", "300000000"), ("2", "2")]),
        ("10만 20 명", [("10만", "100000"), ("20", "20")]),
    ],
)
def test_digits_after_a_space_and_before_another_word_are_another_number(
    text: str, expected: list[tuple[str, str]]
) -> None:
    assert [(item.text, str(item.value)) for item in number.extract(text)] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12억 3456만 7890원", [("12억 3456만 7890", "1234567890")]),
        ("12억 3456만 7890 원", [("12억 3456만 7890", "1234567890")]),
        ("12억 3456만 7890 정도", [("12억 3456만 7890", "1234567890")]),
        ("12억 3456만 7890은", [("12억 3456만 7890", "1234567890")]),
        ("12억 3456만 7890.", [("12억 3456만 7890", "1234567890")]),
        ("12억3456만7890명", [("12억3456만7890", "1234567890")]),
        ("3억 5천만원", [("3억 5천만", "350000000")]),
    ],
)
def test_digits_after_a_space_still_end_a_number_before_money_or_a_particle(
    text: str, expected: list[tuple[str, str]]
) -> None:
    assert [(item.text, str(item.value)) for item in number.extract(text)] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0만", "0"),
        ("영억", "0"),
        ("0억 5천만", "50000000"),
        ("1억 0만", "100000000"),
        ("1억 0천만", "100000000"),
        ("0천만", "0"),
        ("만", "10000"),
        ("억", "100000000"),
    ],
)
def test_a_zero_count_before_a_unit_is_zero_and_a_bare_unit_is_one(
    text: str, expected: str
) -> None:
    assert str(number.parse(text).value) == expected


def test_a_zero_count_is_zero_in_running_text() -> None:
    found = number.extract("잔액 0만 원, 0억 5천만 원")
    assert [(item.text, str(item.value)) for item in found] == [
        ("0만", "0"),
        ("0억 5천만", "50000000"),
    ]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1만5000", "15000"),
        ("1만 5000", "15000"),
        ("1만9999", "19999"),
        ("3억2000만", "320000000"),
        ("1억 9999만", "199990000"),
        ("1천500", "1500"),
        ("2만 3천", "23000"),
        ("십9", "19"),
        ("15천", "15000"),
        ("1.5만500", "15500"),
        ("12.5억300만", "1253000000"),
    ],
)
def test_digits_after_a_unit_fill_the_places_below_it(text: str, value: str) -> None:
    assert str(number.parse(text).value) == value


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("1천1500", "has 1500 where only a number below 1000 fits"),
        ("1만20000", "has 20000 where only a number below 10000 fits"),
        ("1만10000", "has 10000 where only a number below 10000 fits"),
        ("십12", "has 12 where only a number below 10 fits"),
        ("1백100", "has 100 where only a number below 100 fits"),
        ("1만15천", "has 15000 where only a number below 10000 fits"),
        ("1억10000만", "has 100000000 where only a number below 100000000 fits"),
        ("1.5만5천", "has 5000 where only a number below 1000 fits"),
        ("1.5만5000", "has 5000 where only a number below 1000 fits"),
        ("1.5천오백", "has 500 where only a number below 100 fits"),
        ("12.5억3000만", "has 30000000 where only a number below 10000000 fits"),
    ],
)
def test_digits_too_large_for_the_place_after_a_unit_are_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ko/number.py: text: .*{message}$"):
        number.parse(text)


@pytest.mark.parametrize(
    "text",
    ["가격은 1천1500원", "1만20000원 냈다", "1만 20000원", "1.5만5천원", "천1500원"],
)
def test_extract_skips_a_number_too_large_for_its_place(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("가격은 1만5000원", [("1만5000", "15000", True)]),
        ("1천1500원과 300원", [("300", "300", True)]),
        ("백 150명", [("150", "150", True)]),
        ("만 20세", [("20", "20", True)]),
    ],
)
def test_extract_keeps_numbers_that_fit_or_stand_apart(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected
