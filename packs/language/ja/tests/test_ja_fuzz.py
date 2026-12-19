from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.ja import date as dates
from tystio.packs.ja import number, period, quantity, text

FUZZ = settings(max_examples=200, derandomize=True, database=None, deadline=None)
REPRODUCIBLE = settings(derandomize=True, database=None, deadline=None)
PIECES = st.sampled_from(
    [
        "一",
        "二",
        "十",
        "百",
        "千",
        "万",
        "億",
        "兆",
        "〇",
        "壱",
        "五",
        "マイナス",
        "約",
        "余",
        "第",
        "1,000",
        "円",
        "人",
        "明日",
        "来週",
        "金曜日",
        "3日後",
        "令和",
        "元年",
        "2026年",
        "2月",
        "30日",
        "ヶ月",
        "半",
        "月末",
        "キロ",
        "グラム",
        "゛",
        "ｶ",
    ]
    + list("0123456789０９,.-/ ")
)
NEAR = st.lists(PIECES, max_size=8).map("".join)
TEXT = st.text(max_size=40) | NEAR
WHOLE = st.integers(min_value=0, max_value=10**16 - 1)
KANJI_DIGITS = "〇一二三四五六七八九"
SMALL = (("千", 1000), ("百", 100), ("十", 10))
BIG = (("兆", 10**12), ("億", 10**8), ("万", 10**4))


def section(value: int) -> str:
    written = ""
    for unit, size in SMALL:
        count, value = divmod(value, size)
        written += ("" if count == 1 else KANJI_DIGITS[count]) + unit if count else ""
    return written + (KANJI_DIGITS[value] if value else "")


def kanji(value: int) -> str:
    if value == 0:
        return "〇"
    written = ""
    for unit, size in BIG:
        count, value = divmod(value, size)
        written += section(count) + unit if count else ""
    return written + section(value)


@REPRODUCIBLE
@given(WHOLE)
def test_a_number_written_in_kanji_reads_back(value: int) -> None:
    assert number.parse(kanji(value)).value == value


@REPRODUCIBLE
@given(WHOLE)
def test_digits_with_commas_or_full_width_read_as_the_same_number(value: int) -> None:
    wide = str(value).translate(str.maketrans("0123456789", "０１２３４５６７８９"))
    assert number.parse(f"{value:,}").value == number.parse(wide).value == value


@REPRODUCIBLE
@given(WHOLE, st.sampled_from(["", "約"]))
def test_a_number_in_running_text_is_found_once_with_its_place(value: int, before: str) -> None:
    sentence = f"合計{before}{value:,}円です"
    [found] = number.extract(sentence)
    assert (found.value, found.exact) == (Decimal(value), not before)
    assert sentence[found.start : found.end] == found.text


@FUZZ
@given(TEXT)
def test_parse_reads_a_number_or_refuses_with_a_value_error(value: str) -> None:
    try:
        found = number.parse(value)
    except ValueError:
        return
    assert 0 <= found.start <= found.end <= len(value)
    assert found.text == value[found.start : found.end] == found.text.strip()


@FUZZ
@given(TEXT)
def test_extract_finds_ordered_numbers_inside_the_text(value: str) -> None:
    end = 0
    for found in number.extract(value):
        assert end <= found.start < found.end <= len(value)
        assert found.text == value[found.start : found.end]
        end = found.end


@FUZZ
@given(TEXT)
def test_periods_and_quantities_read_or_refuse_with_a_value_error(value: str) -> None:
    for read in (period.parse, quantity.parse):
        try:
            read(value)
        except ValueError:
            pass


@FUZZ
@given(TEXT, st.dates())
def test_resolve_does_not_raise_on_any_text(value: str, today: date) -> None:
    resolved = dates.resolve(value, today)
    assert resolved is None or type(resolved) is date


@FUZZ
@given(TEXT)
def test_normalizing_twice_changes_nothing_more(value: str) -> None:
    once = text.normalize(value)
    assert text.normalize(once) == once
