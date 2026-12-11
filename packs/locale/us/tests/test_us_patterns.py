import pytest

from motif.agent.blocks import pii
from motif.agent.blocks.pii.service import masked_text
from motif.packs.us.patterns import PATTERNS, US_PATTERNS
from scaling import LINEAR_LIMIT, text_growth


def masked(text: str) -> str:
    return masked_text(text, pii.detect(text, PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    ("piece", "prefix"),
    [
        ("1", ""),
        ("2", ""),
        ("123-", ""),
        ("123 45 ", ""),
        ("+1 ", ""),
        ("(202) ", ""),
        ("202 - ", ""),
        (" ", "1"),
        ("-", "12"),
    ],
)
def test_us_patterns_scan_a_long_blob_in_linear_time(piece: str, prefix: str) -> None:
    def scanned(blob: str) -> object:
        return pii.detect(blob, PATTERNS)

    assert text_growth(scanned, piece, prefix=prefix) < LINEAR_LIMIT


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a@b.com 123-45-6789", "[email] [social_security_number]"),
        ("SSN 123 45 6789", "SSN [social_security_number]"),
        ("ITIN 912-70-1234", "ITIN [taxpayer_number]"),
        ("EIN 12-3456789", "EIN [employer_number]"),
        ("call (202) 555-0123", "call [phone_number]"),
        ("call +1 202-555-0123", "call [phone_number]"),
        ("call 1-800-555-0199", "call [phone_number]"),
        ("call 2025550123", "call [phone_number]"),
        ("card 4111 1111 1111 1111", "card [card_number]"),
    ],
)
def test_us_patterns_find_us_numbers_and_the_standard_ones(text: str, expected: str) -> None:
    assert masked(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "000-12-3456",
        "666-12-3456",
        "123-00-4567",
        "123-45-0000",
        "123-45 6789",
        "912-93-1234",
        "routing 123456789",
        "ZIP 12345-6789",
        "date 2026-12-08",
        "call 102-555-0123",
    ],
)
def test_other_numbers_are_left_alone(text: str) -> None:
    assert pii.detect(text, US_PATTERNS) == ()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("SSN １２３－４５－６７８９", "SSN [social_security_number]"),
        ("ITIN 912－70－1234", "ITIN [taxpayer_number]"),
        ("EIN 12－3456789", "EIN [employer_number]"),
        ("call （202）555－0123", "call [phone_number]"),
    ],
)
def test_a_full_width_hyphen_or_bracket_separates_like_an_ascii_one(
    text: str, expected: str
) -> None:
    assert masked(text) == expected
