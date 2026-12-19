from decimal import Decimal

import pytest

from tystio.agent.sdk import json_value
from tystio.packs.ja import number


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("三億五千万", "350000000"),
        ("1億2000万", "120000000"),
        ("1億2,000万", "120000000"),
        ("3億5千万", "350000000"),
        ("3千万", "30000000"),
        ("壱万弐千", "12000"),
        ("壹萬貳阡參佰", "12300"),
        ("参拾伍", "35"),
        ("１２３", "123"),
        ("１，５００", "1500"),
        ("二〇二四", "2024"),
        ("一二三", "123"),
        ("千五百", "1500"),
        ("一千", "1000"),
        ("十", "10"),
        ("十五", "15"),
        ("二十五", "25"),
        ("百", "100"),
        ("百50", "150"),
        ("万", "10000"),
        ("億", "100000000"),
        ("千万", "10000000"),
        ("1兆2000億", "1200000000000"),
        ("一京", "10000000000000000"),
        ("1.5億", "150000000"),
        ("3.5万", "35000"),
        ("0億5千万", "50000000"),
        ("2.5", "2.5"),
        ("零", "0"),
        ("〇", "0"),
        ("マイナス5", "-5"),
        ("-12", "-12"),
        ("－12", "-12"),
        ("△300", "-300"),
        ("▲1,000", "-1000"),
    ],
)
def test_a_japanese_number_is_read_exactly(text: str, value: str) -> None:
    reading = number.parse(text)
    assert (reading.value, str(reading.value), reading.exact) == (Decimal(value), value, True)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("約3億", "300000000"),
        ("約 300", "300"),
        ("およそ三百", "300"),
        ("ほぼ100", "100"),
        ("100余り", "100"),
        ("三十余", "30"),
        ("百余万", "1000000"),
        ("1000前後", "1000"),
        ("50程度", "50"),
        ("200くらい", "200"),
    ],
)
def test_words_of_approximation_make_a_reading_inexact(text: str, value: str) -> None:
    reading = number.parse(text)
    assert (str(reading.value), reading.exact) == (value, False)


def test_the_reading_keeps_its_span() -> None:
    reading = number.parse(" 三億 ")
    assert (reading.text, reading.start, reading.end) == ("三億", 1, 3)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("一一万", "has two numbers in a row"),
        ("五〇万", "has two numbers in a row"),
        ("十百", "misplaces 百"),
        ("百千", "misplaces 千"),
        ("十十", "misplaces 十"),
        ("0千", "misplaces 千"),
        ("15百", "misplaces 百"),
        ("1.5千", "misplaces 千"),
        ("万億", "misplaces 億"),
        ("億万", "misplaces 万"),
        ("一億億", "misplaces 億"),
        ("1.5億2000万", "misplaces 2000"),
        ("12000万", "has 12000 where only a number below 10000 fits"),
        ("1万20000", "has 20000 where only a number below 10000 fits"),
        ("百500", "has 500 where only a number below 100 fits"),
        ("三月", "is not a Japanese number"),
        ("", "is not a Japanese number"),
        ("約", "is not a Japanese number"),
        ("〇" * 41, "has more than 40 digits"),
    ],
)
def test_text_that_is_not_one_number_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/ja/number.py: text: .*{message}"):
        number.parse(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.parse(3)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: must be a string"):
        number.extract(None)  # type: ignore[arg-type]


def values(text: str) -> list[tuple[str, bool]]:
    return [(str(found.value), found.exact) for found in number.extract(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("売上は3億5000万円", [("350000000", True)]),
        ("社員は約1,200人", [("1200", False)]),
        ("予約3件", [("3", True)]),
        ("二人と三台", [("2", True), ("3", True)]),
        ("十日後", [("10", True)]),
        ("千葉に行く", []),
        ("一緒に", []),
        ("第三章と第 2 節", []),
        ("百余万人", [("1000000", False)]),
        ("100余人", [("100", False)]),
        ("100余り", [("100", False)]),
        ("三千円程度", [("3000", False)]),
        ("3,000円ぐらい", [("3000", False)]),
        ("1万人余り", [("10000", False)]),
        ("５人 ほど", [("5", True)]),
        ("5 人ほど", [("5", False)]),
        ("三千円です", [("3000", True)]),
        ("損益は△300", [("-300", True)]),
        ("マイナス5度", [("-5", True)]),
        ("A-5", [("5", True)]),
        ("１，２００円", [("1200", True)]),
        ("3億五", [("300000000", True)]),
        ("12000万円と5円", [("5", True)]),
        ("1、2、3", [("1", True), ("2", True), ("3", True)]),
    ],
)
def test_numbers_are_found_in_running_text(text: str, expected: list[tuple[str, bool]]) -> None:
    assert values(text) == expected


def test_found_numbers_keep_their_place_in_the_original_text() -> None:
    [found] = number.extract("合計１，２００円")
    assert (found.text, found.start, found.end) == ("１，２００", 2, 7)
    assert json_value(found) == {
        "value": "1200",
        "exact": True,
        "text": "１，２００",
        "start": 2,
        "end": 7,
    }


@pytest.mark.parametrize(
    "text",
    ["数百人が集まった", "数千万円の損失", "数十万円", "何百人も", "幾千人", "百数十人", "十数人"],
)
def test_a_vague_count_such_as_suuhyaku_is_not_read_as_a_number(text: str) -> None:
    assert number.extract(text) == ()


@pytest.mark.parametrize(
    ("text", "value"), [("数字は三百人", "300"), ("変数3個", "3"), ("数十人と30人", "30")]
)
def test_a_count_near_the_kanji_for_several_is_still_read(text: str, value: str) -> None:
    assert [(str(item.value), item.exact) for item in number.extract(text)] == [(value, True)]


@pytest.mark.parametrize(
    ("text", "value"), [("5千万円強", "50000000"), ("100人強", "100"), ("3割弱", "3")]
)
def test_kyou_and_jaku_after_a_number_make_it_inexact(text: str, value: str) -> None:
    assert [(str(item.value), item.exact) for item in number.extract(text)] == [(value, False)]
    assert number.parse(text.replace("円", "").replace("人", "").replace("割", "")).exact is False


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("点数百点を取った", "100"),
        ("件数千件", "1000"),
        ("変数十個", "10"),
        ("参加人数百人", "100"),
    ],
)
def test_extract_reads_a_count_after_a_word_ending_in_su(text: str, value: str) -> None:
    assert [(str(item.value), item.exact) for item in number.extract(text)] == [(value, True)]


@pytest.mark.parametrize("text", ["約数百人", "、数百人", "人が数千人"])
def test_extract_skips_a_vague_count_after_a_hedge_or_kana(text: str) -> None:
    assert [item for item in number.extract(text) if item.value >= 100] == []


@pytest.mark.parametrize("text", ["震度5弱の地震", "震度 6強"])
def test_extract_keeps_a_seismic_grade_exact(text: str) -> None:
    assert all(item.exact for item in number.extract(text))
