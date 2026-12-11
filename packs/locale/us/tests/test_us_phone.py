import pytest

from motif.agent.core.values import json_value
from motif.packs.us import phone


@pytest.mark.parametrize(
    ("text", "domestic", "international"),
    [
        ("(202) 555-0123", "(202) 555-0123", "+1 202-555-0123"),
        ("202-555-0123", "(202) 555-0123", "+1 202-555-0123"),
        ("202.555.0123", "(202) 555-0123", "+1 202-555-0123"),
        ("2025550123", "(202) 555-0123", "+1 202-555-0123"),
        ("+1 202 555 0123", "(202) 555-0123", "+1 202-555-0123"),
        ("1-800-555-0199", "(800) 555-0199", "+1 800-555-0199"),
        ("+1 (415) 555-0100", "(415) 555-0100", "+1 415-555-0100"),
        ("２０２-５５５-０１２３", "(202) 555-0123", "+1 202-555-0123"),
    ],
)
def test_a_nanp_number_is_given_in_its_domestic_and_international_forms(
    text: str, domestic: str, international: str
) -> None:
    assert phone.validate(text).value == domestic
    assert phone.format(text) == domestic
    assert phone.format(text, international=True) == international


@pytest.mark.parametrize(
    "text",
    [
        "211 555 0123",
        "911-555-0123",
        "202 411 0123",
        "292 555 0123",
        "102 555 0123",
        "202 155 0123",
        "202 555 012",
        "2 202 555 0123",
        "+2025550123",
        "+44 20 7946 0000",
        "٢٠٢٥٥٥٠١٢٣",
        "abc",
        "",
    ],
)
def test_anything_else_is_refused(text: str) -> None:
    checked = phone.validate(text)
    assert (checked.valid, checked.reason) == (False, "not a NANP telephone number")
    with pytest.raises(ValueError, match=r"^packs/us/phone.py: text: .* is not a NANP telephone"):
        phone.parse(text)
    with pytest.raises(ValueError, match=r"is not a NANP telephone number"):
        phone.format(text)


def test_a_number_is_read_into_its_parts() -> None:
    assert json_value(phone.parse("+1 202-555-0123")) == {
        "area": "202",
        "exchange": "555",
        "line": "0123",
        "value": "+12025550123",
    }


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        phone.validate(2025550123)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: longer than 256 characters"):
        phone.parse("2" * 257)


def test_full_width_hyphens_and_brackets_separate_like_ascii_ones() -> None:
    assert phone.format("（２０２）５５５－０１２３") == "(202) 555-0123"
