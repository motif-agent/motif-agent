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
    ],
)
def test_default_patterns_still_find_ordinary_pii(text: str, expected: str) -> None:
    assert masked(text) == expected
