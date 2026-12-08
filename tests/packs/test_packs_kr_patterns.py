import time

import pytest

from motif.agent.blocks.mask_pii import find_pii
from motif.agent.blocks.mask_pii.service import masked_text
from motif.packs.kr.patterns import PATTERNS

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
