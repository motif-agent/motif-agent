import time

import pytest

from motif.agent.blocks.mask_pii import find_pii
from motif.agent.blocks.mask_pii.service import masked_text
from motif.packs.kr.patterns import KOREAN_PATTERNS, PATTERNS

BLOB_LENGTH = 200_000
TIME_LIMIT_SECONDS = 2.0


def masked(text: str) -> str:
    return masked_text(text, find_pii(text, PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    "blob",
    [
        "1" * BLOB_LENGTH,
        "010 " * (BLOB_LENGTH // 4),
        "02 " * (BLOB_LENGTH // 3),
        "+82-2-" * (BLOB_LENGTH // 6),
        "123-45-" * (BLOB_LENGTH // 7),
        "010 - " * (BLOB_LENGTH // 6),
        "0" + " " * BLOB_LENGTH,
        "1588" + " " * BLOB_LENGTH,
        "880101" + "-" * BLOB_LENGTH,
    ],
)
def test_korean_patterns_scan_a_long_blob_in_linear_time(blob: str) -> None:
    started = time.perf_counter()
    find_pii(blob, PATTERNS)
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a@b.com01012345678", "[email][mobile_phone]"),
        ("010-1234-5678 900101-1234567", "[mobile_phone] [resident_number]"),
        ("집 02-123-4567, 사무실 031)234-5678", "집 [landline_phone], 사무실 031)234-5678"),
        ("+82 2 1234 5678", "[landline_phone]"),
        ("인터넷전화 070-1234-5678", "인터넷전화 [landline_phone]"),
        ("주민번호 0212313456789", "주민번호 [resident_number]"),
        ("카드 1234-5678-9012-3456", "카드 [card_number]"),
        ("주문 2024-1234-5678", "주문 2024-1234-5678"),
    ],
)
def test_korean_patterns_find_korean_numbers_and_the_standard_ones(
    text: str, expected: str
) -> None:
    assert masked(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("주민 880101-1234567", "주민 [resident_number]"),
        ("주민 880101 1234567", "주민 [resident_number]"),
        ("주민 8901011234567", "주민 [resident_number]"),
        ("지역 035-123-4567", "지역 035-123-4567"),
        ("지역 045-123-4567", "지역 045-123-4567"),
        ("지역 065-123-4567", "지역 065-123-4567"),
        ("지역 033-123-4567", "지역 [landline_phone]"),
        ("수신자부담 080-123-4567", "수신자부담 [landline_phone]"),
        (
            "대표 1588-1234, 1644 1234, 1899.1234",
            "대표 [landline_phone], [landline_phone], [landline_phone]",
        ),
        ("대표 15881234", "대표 15881234"),
        ("안심 0507-1234-5678", "안심 [landline_phone]"),
        ("안심 0505-123-4567", "안심 [landline_phone]"),
        ("정보 060-123-4567", "정보 [landline_phone]"),
        ("휴대 010 - 1234 - 5678", "휴대 [mobile_phone]"),
        ("집 02 - 123 - 4567", "집 [landline_phone]"),
        ("+82 - 10 - 1234 - 5678", "[mobile_phone]"),
    ],
)
def test_korean_patterns_follow_the_numbering_plan(text: str, expected: str) -> None:
    assert masked(text) == expected


def test_a_korean_barcode_is_not_a_resident_number() -> None:
    text = "상품 바코드 8801043014809 입니다"
    assert find_pii(text, KOREAN_PATTERNS) == ()
    assert [finding.kind for finding in find_pii("8801011234567", KOREAN_PATTERNS)] == []
    found = find_pii("880101-1234567", KOREAN_PATTERNS)
    assert [finding.kind for finding in found] == ["resident_number"]
