import time

import pytest

from motif.agent.blocks.mask_pii import DEFAULT_PATTERNS, find_pii
from motif.agent.blocks.mask_pii.service import masked_text

BLOB_LENGTH = 200_000
TIME_LIMIT_SECONDS = 2.0


def masked(text: str) -> str:
    return masked_text(text, find_pii(text, DEFAULT_PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    "blob",
    [
        "0123456789abcdef" * (BLOB_LENGTH // 16),
        "a." * (BLOB_LENGTH // 2),
        "a@" + "a." * (BLOB_LENGTH // 2),
        "a@" * (BLOB_LENGTH // 2),
        "1" * BLOB_LENGTH,
        "010 " * (BLOB_LENGTH // 4),
        "02 " * (BLOB_LENGTH // 3),
        "3782 " * (BLOB_LENGTH // 5),
        "+82-2-" * (BLOB_LENGTH // 6),
    ],
)
def test_default_patterns_scan_a_long_blob_in_linear_time(blob: str) -> None:
    started = time.perf_counter()
    find_pii(blob, DEFAULT_PATTERNS)
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a@b.co", "[email]"),
        ("user.name+tag@example.co.kr", "[email]"),
        ("메일은 hong@example.com 입니다", "메일은 [email] 입니다"),
        ("홍길동hong@example.com", "홍길동[email]"),
        ("<hong@example.com>", "<[email]>"),
        ("(hong@example.com),", "([email]),"),
        ("mailto:hong@example.com", "mailto:[email]"),
        ("a@b.com01012345678", "[email][mobile_phone]"),
        ("010-1234-5678 900101-1234567", "[mobile_phone] [resident_number]"),
        ("카드 1234-5678-9012-3456", "카드 [card_number]"),
        ("user@localhost", "user@localhost"),
        ("아멕스 3782-822463-10005 결제", "아멕스 [card_number] 결제"),
        ("378282246310005", "[card_number]"),
        ("다이너스 3056 930902 5904", "다이너스 [card_number]"),
        ("집 02-123-4567, 사무실 031)234-5678", "집 [landline_phone], 사무실 031)234-5678"),
        ("+82 2 1234 5678", "[landline_phone]"),
        ("인터넷전화 070-1234-5678", "인터넷전화 [landline_phone]"),
        ("주민번호 0212313456789", "주민번호 [resident_number]"),
        ("주문 2024-1234-5678", "주문 2024-1234-5678"),
        ("버전 1.0.2-1234", "버전 1.0.2-1234"),
    ],
)
def test_default_patterns_still_find_ordinary_pii(text: str, expected: str) -> None:
    assert masked(text) == expected
