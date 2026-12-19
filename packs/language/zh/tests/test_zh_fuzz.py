from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.zh import date as dates
from tystio.packs.zh import number

FUZZ = settings(max_examples=200, derandomize=True, database=None, deadline=None)
PIECES = st.sampled_from(
    [
        "一",
        "二",
        "两",
        "十",
        "百",
        "千",
        "万",
        "亿",
        "零",
        "点",
        "五",
        "负",
        "约",
        "第",
        "1,000",
        "元",
        "个",
        "明天",
        "后天",
        "下周",
        "星期五",
        "三天后",
        "2026年",
        "2月",
        "30日",
        "号",
        "上个月",
        "月底",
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
    assert 0 <= found.start <= found.end <= len(text)
    assert found.text == text[found.start : found.end] == found.text.strip()
    assert number.parse(found.text).value == found.value


@FUZZ
@given(TEXT)
def test_extract_finds_ordered_numbers_inside_the_text(text: str) -> None:
    end = 0
    for found in number.extract(text):
        assert end <= found.start < found.end <= len(text)
        assert found.text == text[found.start : found.end]
        end = found.end


@FUZZ
@given(TEXT, st.dates())
def test_resolve_does_not_raise_on_any_text(text: str, today: date) -> None:
    resolved = dates.resolve(text, today)
    assert resolved is None or type(resolved) is date
