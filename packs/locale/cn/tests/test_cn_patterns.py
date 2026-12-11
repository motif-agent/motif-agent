import pytest

from motif.agent.blocks import pii
from motif.agent.blocks.pii.service import masked_text
from motif.packs.cn.patterns import CHINESE_PATTERNS, PATTERNS
from scaling import LINEAR_LIMIT, text_growth


def masked(text: str) -> str:
    return masked_text(text, pii.detect(text, PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    ("piece", "prefix"),
    [
        ("1", ""),
        ("138 ", ""),
        ("010 ", ""),
        ("+86-", ""),
        ("0086 ", ""),
        ("(0", ""),
        (" ", "0"),
        ("9", "E"),
        ("A", "91"),
        ("19900307", "110101"),
    ],
)
def test_chinese_patterns_scan_a_long_blob_in_linear_time(piece: str, prefix: str) -> None:
    def scanned(blob: str) -> object:
        return pii.detect(blob, PATTERNS)

    assert text_growth(scanned, piece, prefix=prefix) < LINEAR_LIMIT


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a@b.com13812345678", "[email][mobile_phone]"),
        (
            "手机 138 1234 5678，身份证 110101199003071233",
            "手机 [mobile_phone]，身份证 [resident_number]",
        ),
        ("+86 138-1234-5678", "[mobile_phone]"),
        ("0086 13812345678", "[mobile_phone]"),
        ("电话 010-62345678", "电话 [landline_phone]"),
        ("电话 (0755) 2345 6789", "电话 [landline_phone]"),
        ("电话 +86 10 6234 5678", "电话 [landline_phone]"),
        ("电话 0571-823-4567", "电话 [landline_phone]"),
        ("代码 91110108MA01ABCDEN", "代码 [credit_code]"),
        ("护照 E12345678 和 EA1234567", "护照 [passport_number] 和 [passport_number]"),
        ("号码 11010119900307125x", "号码 [resident_number]"),
        ("卡 6222 0212 3456 7890", "卡 [card_number]"),
    ],
)
def test_chinese_patterns_find_chinese_numbers_and_the_standard_ones(
    text: str, expected: str
) -> None:
    assert masked(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "订单 12812345678",
        "日期 2026-12-08",
        "编号 1101011990030712331",
        "电话 026-62345678",
        "代码 0Z110108MA01ABCDEN",
        "护照 EI1234567",
        "价格 100000 元",
    ],
)
def test_other_numbers_are_left_alone(text: str) -> None:
    assert pii.detect(text, CHINESE_PATTERNS) == ()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("电话 ０１０－６２３４５６７８", "电话 [landline_phone]"),
        ("电话 （010）6234 5678", "电话 [landline_phone]"),
        ("手机 １３８－１２３４－５６７８", "手机 [mobile_phone]"),
    ],
)
def test_a_full_width_hyphen_or_bracket_separates_like_an_ascii_one(
    text: str, expected: str
) -> None:
    assert masked(text) == expected
