from decimal import Decimal

import pytest

from tystio.packs.en import number


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("three hundred fifty million", "350000000"),
        ("Three hundred and fifty million", "350000000"),
        ("350 million", "350000000"),
        ("3.5 billion", "3500000000"),
        ("1,234", "1234"),
        ("3.25", "3.25"),
        ("twenty-five", "25"),
        ("ninety-nine", "99"),
        ("a hundred", "100"),
        ("an hundred", "100"),
        ("a million", "1000000"),
        ("one thousand and five", "1005"),
        ("two thousand twenty-six", "2026"),
        ("twelve hundred", "1200"),
        ("3 million 500 thousand", "3500000"),
        ("one hundred thousand", "100000"),
        ("zero", "0"),
        ("minus 5", "-5"),
        ("negative twelve", "-12"),
        ("-12", "-12"),
        ("thousand", "1000"),
        ("hundred", "100"),
        ("5 hundred", "500"),
        ("5 thousand", "5000"),
        ("1 million 5 hundred", "1000500"),
        ("2.5 hundred", "250"),
        ("1,000", "1000"),
    ],
)
def test_an_english_number_is_read_exactly(text: str, value: str) -> None:
    reading = number.parse(text)
    assert (reading.value, str(reading.value), reading.exact) == (Decimal(value), value, True)


@pytest.mark.parametrize(
    "text",
    ["about 3 million", "Around 40", "30 or so", "forty odd", "~5", "approx 5000", "approx. 300"],
)
def test_words_of_approximation_make_a_reading_inexact(text: str) -> None:
    assert number.parse(text).exact is False


def test_the_reading_keeps_its_span() -> None:
    reading = number.parse(" five hundred ")
    assert (reading.text, reading.start, reading.end) == ("five hundred", 1, 13)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("one one", "has two numbers in a row"),
        ("twenty twelve", "has two numbers in a row"),
        ("5 five", "has two numbers in a row"),
        ("twenty thirty", "has two numbers in a row"),
        ("hundred hundred", "misplaces 'hundred'"),
        ("five hundred twenty hundred", "misplaces 'hundred'"),
        ("million thousand", "misplaces 'thousand'"),
        ("thousand million", "misplaces 'million'"),
        ("150 hundred", "misplaces 'hundred'"),
        ("and five", "has a misplaced 'and'"),
        ("five and", "has a misplaced 'and'"),
        ("a", "has a misplaced 'a'"),
        ("a five", "has a misplaced 'a'"),
        ("dozen", "misplaces 'dozen'"),
        ("twenty dozen", "misplaces 'dozen'"),
        ("two dozen five", "has a word after 'dozen'"),
        ("the", "is not an English number"),
        ("five apples", "is not an English number"),
        ("five x six", "is not an English number"),
        ("five 5", "has two numbers in a row"),
        ("1 million 500", "has two numbers in a row"),
        ("fivesix", "is not an English number"),
        ("", "is not an English number"),
    ],
)
def test_text_that_is_not_one_number_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/en/number.py: text: .*{message}"):
        number.parse(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.parse(3)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.extract(None)  # type: ignore[arg-type]


def found(text: str) -> list[tuple[str, str, bool]]:
    return [(item.text, str(item.value), item.exact) for item in number.extract(text)]


def test_numbers_are_found_in_running_text_with_their_positions() -> None:
    text = "Rent is 1.5 million a year, deposit three hundred fifty thousand."
    readings = number.extract(text)
    assert [(item.text, str(item.value)) for item in readings] == [
        ("1.5 million", "1500000"),
        ("three hundred fifty thousand", "350000"),
    ]
    assert all(text[item.start : item.end] == item.text for item in readings)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("No one came, but twenty-five people left.", [("twenty-five", "25", True)]),
        ("He has one of them", [("one", "1", True)]),
        ("a hundred and five dogs", [("a hundred and five", "105", True)]),
        ("about 30 or so", [("30", "30", False)]),
        ("in 2026 we hired 3,500 people", [("2026", "2026", True), ("3,500", "3500", True)]),
        ("COVID-19 cases rose by 5 and then six", [("5", "5", True), ("six", "6", True)]),
        ("five six", [("five", "5", True), ("six", "6", True)]),
        ("1.5 million 2026 budget", [("1.5 million", "1500000", True), ("2026", "2026", True)]),
    ],
)
def test_numbers_in_running_text(text: str, expected: list[tuple[str, str, bool]]) -> None:
    assert found(text) == expected


@pytest.mark.parametrize("text", ["the one I like", "no one", "a cat and a dog", "someone"])
def test_pronouns_and_articles_are_not_numbers(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize("text", ["aboutfive", "minustwo"])
def test_a_word_prefix_needs_a_space_after_it(text: str) -> None:
    with pytest.raises(ValueError, match="is not an English number"):
        number.parse(text)


def test_symbols_and_whole_words_still_mark_a_number() -> None:
    assert (number.parse("~5").exact, number.parse("-5").value) == (False, Decimal(-5))
    assert [found.exact for found in number.extract("roundabout 5 and about 6")] == [True, False]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("profits fell to -3.2 percent", [("-3.2", "-3.2", True)]),
        ("temperatures of minus five", [("minus five", "-5", True)]),
        ("Negative 12 votes", [("Negative 12", "-12", True)]),
        ("about -5 degrees", [("-5", "-5", False)]),
        ("(-7)", [("-7", "-7", True)]),
        ("1.5-2.0 metres", [("1.5", "1.5", True), ("2.0", "2", True)]),
        ("pages 3 - 5", [("3", "3", True), ("5", "5", True)]),
        ("x-5", []),
        ("five minus three", [("five", "5", True), ("three", "3", True)]),
        ("5 -3", [("5", "5", True), ("3", "3", True)]),
        ("5, then minus 3", [("5", "5", True), ("minus 3", "-3", True)]),
    ],
)
def test_extracted_numbers_keep_their_sign(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("weighs 2.5kg", [("2.5", "2.5", True)]),
        ("12,345kg", [("12,345", "12345", True)]),
        ("1,234,567km", [("1,234,567", "1234567", True)]),
        ("$3.5bn deal", [("3.5bn", "3500000000", True)]),
        ("1.5x faster", [("1.5", "1.5", True)]),
        ("the 21st century and the 3rd day", []),
        ("1,2,3", [("1", "1", True), ("2", "2", True), ("3", "3", True)]),
        ("5,6 and 7", [("5", "5", True), ("6", "6", True), ("7", "7", True)]),
        ("Section 3.2.1 and 1.2.3.4", []),
        ("version 2. Then 3.", [("2", "2", True), ("3", "3", True)]),
    ],
)
def test_digits_are_read_whole_and_never_merged(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "exact"),
    [
        ("about $5 million", False),
        ("around €40", False),
        ("approx 5000 people", False),
        ("approx. 300 people", False),
        ("approximately 3", False),
        ("$5 million", True),
    ],
)
def test_approximation_words_reach_past_currency_symbols(text: str, exact: bool) -> None:
    assert [item.exact for item in number.extract(text)] == [exact]


@pytest.mark.parametrize(
    "text",
    [
        "the twenty-first century",
        "two-thirds of voters",
        "one-half",
        "one hundred twenty-fifth anniversary",
        "no-one came",
        "No-one",
    ],
)
def test_ordinals_fractions_and_no_one_are_not_numbers(text: str) -> None:
    assert found(text) == []


def test_a_compound_word_that_is_not_an_ordinal_still_counts() -> None:
    assert found("a twenty-five-year plan") == [("twenty-five", "25", True)]
    assert found("a five-month course") == [("five", "5", True)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("€2.1m, 5k", [("2.1m", "2100000", True), ("5k", "5000", True)]),
        ("$5K.", [("5K", "5000", True)]),
        ("£2tn budget", [("2tn", "2000000000000", True)]),
        ("¥3Mn", [("3Mn", "3000000", True)]),
        ("$4mn and $1 bn", [("4mn", "4000000", True), ("1", "1", True)]),
        ("5bn", [("5bn", "5000000000", True)]),
        ("we sold 5k units", [("5k", "5000", True)]),
        ("10M people", [("10M", "10000000", True)]),
        ("2.5K and 3mn", [("2.5K", "2500", True), ("3mn", "3000000", True)]),
        ("about 5k", [("5k", "5000", False)]),
        ("5km and $5kg", [("5", "5", True), ("5", "5", True)]),
        ("5mm and 10MB", [("5", "5", True), ("10", "10", True)]),
        ("5 m and 5 k", [("5", "5", True), ("5", "5", True)]),
    ],
)
def test_a_glued_suffix_scales_the_digits_before_it(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


@pytest.mark.parametrize("text", ["5m tall", "a 5m budget"])
def test_a_bare_lowercase_m_without_a_currency_symbol_is_left_out(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize(
    ("text", "value", "exact"),
    [
        ("2k", "2000", True),
        ("$1.5m", "1500000", True),
        ("5M", "5000000", True),
        ("-$2bn", "-2000000000", True),
        ("about $5k", "5000", False),
        ("5k or so", "5000", False),
        ("$ 3bn", "3000000000", True),
        ("$5", "5", True),
    ],
)
def test_parse_reads_a_currency_symbol_and_a_glued_suffix_as_extract_does(
    text: str, value: str, exact: bool
) -> None:
    parsed = number.parse(text)
    assert (str(parsed.value), parsed.exact, parsed.text) == (value, exact, text)
    assert [(item.value, item.exact) for item in number.extract(text)] == [
        (parsed.value, parsed.exact)
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [("5m", "may be metres or million"), ("$", "is not an English number"), ("5 k", "is not")],
)
def test_parse_refuses_a_bare_m_and_a_lone_symbol(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/en/number.py: text: .*{message}"):
        number.parse(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a million and a half dollars", [("a million and a half", "1500000", True)]),
        ("one and a half", [("one and a half", "1.5", True)]),
        ("twenty and a half", [("twenty and a half", "20.5", True)]),
        ("3 and a half million", [("3 and a half million", "3500000", True)]),
        ("a hundred and a half", [("a hundred and a half", "150", True)]),
        (
            "a million and a half five",
            [("a million and a half", "1500000", True), ("five", "5", True)],
        ),
        (
            "a million and a half twenty",
            [("a million and a half", "1500000", True), ("twenty", "20", True)],
        ),
        (
            "a million and a half thousand",
            [("a million and a half", "1500000", True), ("thousand", "1000", True)],
        ),
        ("half a million", [("a million", "1000000", True)]),
        ("one and a hundred", [("one", "1", True), ("a hundred", "100", True)]),
    ],
)
def test_and_a_half_adds_half_of_the_word_before_it(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected


def test_a_half_on_its_own_is_refused() -> None:
    with pytest.raises(ValueError, match="has a misplaced 'half'"):
        number.parse("half")
    assert number.parse("a million and a half").value == 1500000


def test_a_sign_before_a_currency_symbol_negates_the_amount() -> None:
    read = [(found.text, found.value) for found in number.extract("-$2bn loss, minus €5")]
    assert read == [("-$2bn", Decimal("-2000000000")), ("minus €5", Decimal("-5"))]


def test_full_width_digits_are_read_and_other_scripts_are_refused() -> None:
    assert number.parse("３ million").value == Decimal("3000000")
    with pytest.raises(
        ValueError, match=r"^packs/en/number.py: text: '٣ million' is not an English"
    ):
        number.parse("٣ million")


@pytest.mark.parametrize(
    "text",
    [
        "several hundred people",
        "a few thousand dollars",
        "a couple hundred",
        "a couple of million",
        "Several hundred thousand",
    ],
)
def test_a_vague_count_such_as_several_hundred_is_not_read_as_a_number(text: str) -> None:
    assert found(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a few 300 people", [("300", "300", True)]),
        ("a hundred people", [("a hundred", "100", True)]),
        ("few, three hundred", [("three hundred", "300", True)]),
    ],
)
def test_a_count_after_few_is_read_when_it_is_not_a_bare_scale(
    text: str, expected: list[tuple[str, str, bool]]
) -> None:
    assert found(text) == expected
