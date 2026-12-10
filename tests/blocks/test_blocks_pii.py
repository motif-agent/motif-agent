import time

import pytest

from motif.agent.blocks import pii
from motif.agent.blocks.pii import DEFAULT_PATTERNS
from motif.agent.blocks.pii.service import masked_text

BLOB_LENGTH = 200_000
TIME_LIMIT_SECONDS = 2.0


def masked(text: str) -> str:
    return masked_text(text, pii.detect(text, DEFAULT_PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    "blob",
    [
        "0123456789abcdef" * (BLOB_LENGTH // 16),
        "a." * (BLOB_LENGTH // 2),
        "a@" + "a." * (BLOB_LENGTH // 2),
        "a@" * (BLOB_LENGTH // 2),
        "1" * BLOB_LENGTH,
        "3782 " * (BLOB_LENGTH // 5),
        "3782." * (BLOB_LENGTH // 5),
        "1234-567890-" * (BLOB_LENGTH // 12),
    ],
)
def test_default_patterns_scan_a_long_blob_in_linear_time(blob: str) -> None:
    started = time.perf_counter()
    pii.detect(blob, DEFAULT_PATTERNS)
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
        ("010-1234-5678 900101-1234567", "010-1234-5678 900101-1234567"),
        ("카드 1234-5678-9012-3456", "카드 [card_number]"),
        ("user@localhost", "user@localhost"),
        ("아멕스 3782-822463-10005 결제", "아멕스 [card_number] 결제"),
        ("378282246310005", "[card_number]"),
        ("다이너스 3056 930902 5904", "다이너스 [card_number]"),
        ("주문 2024-1234-5678", "주문 2024-1234-5678"),
        ("버전 1.0.2-1234", "버전 1.0.2-1234"),
    ],
)
def test_default_patterns_find_pii_of_any_country(text: str, expected: str) -> None:
    assert masked(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("9999 888888 77777", "[card_number]"),
        ("9999-888888-7777", "[card_number]"),
        ("1234 5678 9012 3456", "[card_number]"),
        ("1234 5678 9012 3456 789", "[card_number]"),
        ("1234.5678.9012.3456", "[card_number]"),
        ("1234.5678.9012.3456.789", "[card_number]"),
        ("3782.822463.10005", "[card_number]"),
        ("3056.930902.5904", "[card_number]"),
        ("4111111111111111", "[card_number]"),
        ("4222222222222", "[card_number]"),
        ("30569309025904", "[card_number]"),
        ("378282246310005", "[card_number]"),
        ("4111111111111111110", "[card_number]"),
        ("４１１１１１１１１１１１１１１１", "[card_number]"),
        ("카드번호4111111111111111입니다", "카드번호[card_number]입니다"),
        ("1234567890123456", "1234567890123456"),
        ("1234567890123", "1234567890123"),
        ("8801043014809", "8801043014809"),
        ("1765432109876", "1765432109876"),
        ("9001011234567", "9001011234567"),
        ("12345678901234", "12345678901234"),
        ("12345678901234567", "12345678901234567"),
        ("123456789012345678", "123456789012345678"),
        ("1234567890123456789", "1234567890123456789"),
        ("4111111111111112", "4111111111111112"),
        ("123456789012", "123456789012"),
        ("12345678901234567890", "12345678901234567890"),
        ("1234 5678 9012", "1234 5678 9012"),
        ("1234.5678.9012", "1234.5678.9012"),
        ("91234-5678-9012-3456", "91234-5678-9012-3456"),
        ("1234-5678-9012-34567", "1234-5678-9012-34567"),
    ],
)
def test_the_default_card_pattern_follows_groupings_and_the_luhn_check_not_issuers(
    text: str, expected: str
) -> None:
    assert masked(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("code 123-4567 end", "code [code] end"),
        ("code １２３-４５６７ end", "code [code] end"),
        ("code ١٢٣-٤٥٦٧ end", "code [code] end"),
    ],
)
def test_patterns_find_full_width_and_other_script_digits_and_mask_the_original(
    text: str, expected: str
) -> None:
    from motif.agent.blocks.pii.service import detect

    findings = detect(text, {"code": (r"(?<![0-9])[0-9]{3}-[0-9]{4}(?![0-9])",)})
    assert masked_text(text, findings, "[{kind}]") == expected


def test_the_luhn_check_applies_only_to_the_card_number_kind() -> None:
    assert pii.detect("8801043014809", {"barcode": (r"[0-9]{13}",)}) == (
        pii.PiiFinding("barcode", 0, 13),
    )
    assert pii.detect("8801043014809", {"card_number": (r"[0-9]{13}",)}) == ()
