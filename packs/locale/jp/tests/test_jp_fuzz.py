from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.jp import identifier, phone, postal

FUZZ = settings(max_examples=200, derandomize=True, database=None, deadline=None)
PIECES = st.sampled_from(
    ["0", "1", "3", "9", "090", "0120", "+81", "(0)", "〒", "郵便番号", "-", " ", "－", "ー", "１"]
)
NEAR = st.lists(PIECES, max_size=12).map("".join)
TEXT = st.text(max_size=40) | NEAR


@FUZZ
@given(TEXT)
def test_checks_answer_any_text_without_raising(text: str) -> None:
    for kind in identifier.KINDS:
        checked = identifier.validate(text, kind)  # type: ignore[arg-type]
        assert checked.valid is (checked.reason is None)
    assert phone.validate(text).valid in (True, False)
    assert postal.validate(text).valid in (True, False)


@FUZZ
@given(TEXT)
def test_a_valid_phone_reads_back_from_its_e164_form(text: str) -> None:
    checked = phone.validate(text)
    if checked.valid:
        assert phone.parse(checked.value).value == checked.value
        assert phone.parse(text).kind == phone.parse(checked.value).kind


@FUZZ
@given(TEXT)
def test_detection_finds_ordered_spans_inside_the_text(text: str) -> None:
    for found in (identifier.detect(text), postal.detect(text)):
        end = 0
        for item in found:
            assert end <= item.start < item.end <= len(text)
            end = item.end
