import pytest

from motif.agent.blocks import pii
from motif.agent.blocks.pii.service import masked_text
from motif.packs.jp.patterns import JAPANESE_PATTERNS, PATTERNS
from scaling import LINEAR_LIMIT, text_growth


def masked(text: str) -> str:
    return masked_text(text, pii.detect(text, PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    ("piece", "prefix"),
    [
        ("1", ""),
        ("090 ", ""),
        ("03 ", ""),
        ("+81-3-", ""),
        ("1234-", ""),
        ("045 - ", ""),
        (" ", "0"),
        ("-", "0422"),
    ],
)
def test_japanese_patterns_scan_a_long_blob_in_linear_time(piece: str, prefix: str) -> None:
    def scanned(blob: str) -> object:
        return pii.detect(blob, PATTERNS)

    assert text_growth(scanned, piece, prefix=prefix) < LINEAR_LIMIT


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("携帯 090-1234-5678", "携帯 [mobile_phone]"),
        ("携帯 09012345678", "携帯 [mobile_phone]"),
        ("+81 90 1234 5678", "[mobile_phone]"),
        ("自宅 03-1234-5678", "自宅 [landline_phone]"),
        ("自宅 0312345678", "自宅 [landline_phone]"),
        ("+81 3 1234 5678", "[landline_phone]"),
        ("横浜 045-123-4567", "横浜 [landline_phone]"),
        ("所沢 04-2922-1234", "所沢 [landline_phone]"),
        ("武蔵野 0422-12-3456", "武蔵野 [landline_phone]"),
        ("音威子府 01656-5-1234", "音威子府 [landline_phone]"),
        ("IP 050-1234-5678", "IP [landline_phone]"),
        ("番号 1234 5678 9018", "番号 [individual_number]"),
        ("番号 123456789018", "番号 [individual_number]"),
        ("番号 １２３４－５６７８－９０１８", "番号 [individual_number]"),
        ("a@b.jp 090-1234-5678", "[email] [mobile_phone]"),
        ("フリー 0120-123-456", "フリー 0120-123-456"),
        ("法人 7000012050002", "法人 7000012050002"),
        ("横浜 0451234567", "横浜 0451234567"),
        ("1234-5678 9018", "1234-5678 9018"),
    ],
)
def test_japanese_numbers_are_masked(text: str, expected: str) -> None:
    assert masked(text) == expected


def test_japanese_kinds_come_before_the_standard_ones() -> None:
    assert list(PATTERNS)[: len(JAPANESE_PATTERNS)] == list(JAPANESE_PATTERNS)
    assert set(pii.DEFAULT_PATTERNS) < set(PATTERNS)
