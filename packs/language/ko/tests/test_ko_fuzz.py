from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from motif.packs.ko import date as dates
from motif.packs.ko import number

FUZZ = settings(max_examples=200, derandomize=True, database=None, deadline=None)
PIECES = st.sampled_from(
    [
        "일",
        "이",
        "삼",
        "십",
        "백",
        "천",
        "만",
        "억",
        "조",
        "하나",
        "둘",
        "스물",
        "약",
        "마이너스",
        "1,000",
        "원",
        "개",
        "번째",
        "점",
        "오",
        "내일",
        "모레",
        "다음 주",
        "금요일",
        "3일 후",
        "2026년",
        "2월",
        "30일",
        "지난달",
        "말일",
    ]
    + list("0123456789０９,.-/ ")
)
NEAR = st.lists(PIECES, max_size=8).map("".join)
TEXT = st.text(max_size=40) | NEAR


@FUZZ
@given(TEXT)
def test_parse_reads_a_number_or_refuses_with_a_value_error(text: str) -> None:
    try:
        found = number.parse(text)
    except ValueError:
        return
    assert text[found.start : found.end].strip() == text[found.start : found.end]
    assert 0 <= found.start <= found.end <= len(text)


@FUZZ
@given(TEXT)
def test_extract_finds_ordered_numbers_inside_the_text(text: str) -> None:
    end = 0
    for found in number.extract(text):
        assert end <= found.start < found.end <= len(text)
        assert len(found.text) == found.end - found.start
        end = found.end


@FUZZ
@given(TEXT, st.dates())
def test_a_date_expression_resolves_to_one_date_or_none(text: str, today: date) -> None:
    assert dates.resolve(text, today) is None or isinstance(dates.resolve(text, today), date)
