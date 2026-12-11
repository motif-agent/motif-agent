import pytest

from motif.agent.core.values import json_value
from motif.packs.jp import postal


@pytest.mark.parametrize(
    "text",
    ["100-8994", "1008994", "〒100-8994", "〒 100-8994", "〒１００－８９９４", " 100 8994 "],
)
def test_a_postal_code_is_valid_as_three_and_four_digits(text: str) -> None:
    checked = postal.validate(text)
    assert (checked.valid, checked.value, checked.reason) == (True, "100-8994", None)


@pytest.mark.parametrize("text", ["100-899", "10-08994", "〒", "abc-defg", "100-89945"])
def test_other_text_is_not_a_postal_code(text: str) -> None:
    checked = postal.validate(text)
    assert (checked.valid, checked.reason) == (False, "a postal code has 7 digits, as NNN-NNNN")


def test_codes_are_found_after_the_postal_mark_or_label() -> None:
    text = "〒100-8994 東京都、郵便番号：１５０－０００２、電話 123-4567、〒1234567890"
    found = postal.detect(text)
    assert [item.value for item in found] == ["100-8994", "150-0002"]
    assert text[found[1].start : found[1].end] == "１５０－０００２"
    assert json_value(found[0]) == {"value": "100-8994", "start": 1, "end": 9}


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/jp/postal.py: text: must be a string"):
        postal.validate(1008994)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/jp/postal.py: text: must be a string"):
        postal.detect(None)  # type: ignore[arg-type]
