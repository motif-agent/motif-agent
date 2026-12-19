import pytest

from tystio.agent.blocks import pii
from tystio.agent.blocks.pii import DEFAULT_PATTERNS
from tystio.agent.blocks.pii.service import masked_text
from tystio.agent.sdk.testing import LINEAR_LIMIT, text_growth


def masked(text: str) -> str:
    return masked_text(text, pii.detect(text, DEFAULT_PATTERNS), "[{kind}]")


@pytest.mark.parametrize(
    ("piece", "prefix"),
    [
        ("0123456789abcdef", ""),
        ("a.", ""),
        ("a.", "a@"),
        ("a@", ""),
        ("1", ""),
        ("3782 ", ""),
        ("3782.", ""),
        ("1234-567890-", ""),
        ("é", ""),
        ("é.", "é@"),
        ("1234 \u2013 ", ""),
        ("1234  /  ", ""),
        ("1234   ", ""),
        ("4111_", ""),
    ],
)
def test_default_patterns_scan_a_long_blob_in_linear_time(piece: str, prefix: str) -> None:
    def scanned(blob: str) -> object:
        return pii.detect(blob, DEFAULT_PATTERNS)

    assert text_growth(scanned, piece, prefix=prefix) < LINEAR_LIMIT


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a@b.co", "[email]"),
        ("user.name+tag@example.co.kr", "[email]"),
        ("메일은 hong@example.com 입니다", "메일은 [email] 입니다"),
        ("홍길동hong@example.com", "[email]"),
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
        ("mail josé@example.com now", "mail [email] now"),
        ("mail jöhn.smith@example.com", "mail [email]"),
        ("mail jo\u0308hn.smith@example.com", "mail [email]"),
        ("홍길동@example.co.kr", "[email]"),
        ("Ünïcödé.ñame+tag@example.org,", "[email],"),
    ],
)
def test_the_default_email_pattern_masks_a_whole_unicode_local_part(
    text: str, expected: str
) -> None:
    assert masked(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("card 4111  1111 1111 1111", "card [card_number]"),
        ("card 4111\u20131111\u20131111\u20131111", "card [card_number]"),
        ("card 4111\u20141111\u20141111\u20141111", "card [card_number]"),
        ("card 4111 - 1111 - 1111 - 1111", "card [card_number]"),
        ("card 4111/1111/1111/1111", "card [card_number]"),
        ("card 4111_1111_1111_1111", "card [card_number]"),
        ("card 3782\u2013822463\u201310005", "card [card_number]"),
        ("card 1234/5678/9012/3456", "card 1234/5678/9012/3456"),
        ("card 1234  5678  9012  3456", "card 1234  5678  9012  3456"),
        ("card 1234_5678_9012_3456", "card 1234_5678_9012_3456"),
        ("card 4111    1111 1111 1111", "card 4111    1111 1111 1111"),
        ("card 4111 -- 1111 -- 1111 -- 1111", "card 4111 -- 1111 -- 1111 -- 1111"),
    ],
)
def test_the_default_card_pattern_accepts_other_separators_when_luhn_passes(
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
    from tystio.agent.blocks.pii.service import detect

    findings = detect(text, {"code": (r"(?<![0-9])[0-9]{3}-[0-9]{4}(?![0-9])",)})
    assert masked_text(text, findings, "[{kind}]") == expected


def test_the_luhn_check_applies_only_to_the_card_number_kind() -> None:
    assert pii.detect("8801043014809", {"barcode": (r"[0-9]{13}",)}) == (
        pii.PiiFinding("barcode", 0, 13),
    )
    assert pii.detect("8801043014809", {"card_number": (r"[0-9]{13}",)}) == ()


@pytest.mark.parametrize(
    ("pattern", "text", "span"),
    [
        (r"[0-9]{4}\*{8}[0-9]{4}", "paid with 4111********1234 today", (10, 26)),
        (r"card no\. [0-9]{4}(?:\s[0-9]{4}){3}", "card no. 4111 1111 1111 1112", (0, 28)),
    ],
)
def test_a_custom_card_pattern_with_other_text_needs_no_luhn_check(
    pattern: str, text: str, span: tuple[int, int]
) -> None:
    assert pii.detect(text, {"card_number": (pattern,)}) == (pii.PiiFinding("card_number", *span),)
