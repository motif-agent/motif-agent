import pytest

from motif.agent.core.values import json_value
from motif.packs.jp import phone


@pytest.mark.parametrize(
    ("text", "kind", "value", "national"),
    [
        ("090-1234-5678", "mobile", "+819012345678", "090-1234-5678"),
        ("08012345678", "mobile", "+818012345678", "080-1234-5678"),
        ("070 1234 5678", "mobile", "+817012345678", "070-1234-5678"),
        ("+81 90 1234 5678", "mobile", "+819012345678", "090-1234-5678"),
        ("+819012345678", "mobile", "+819012345678", "090-1234-5678"),
        ("＋８１ ９０ １２３４ ５６７８", "mobile", "+819012345678", "090-1234-5678"),
        ("０９０－１２３４－５６７８", "mobile", "+819012345678", "090-1234-5678"),
        ("090ー1234ー5678", "mobile", "+819012345678", "090-1234-5678"),
        ("050-1234-5678", "internet", "+815012345678", "050-1234-5678"),
        ("0120-123-456", "freephone", "+81120123456", "0120-123-456"),
        ("0800-123-4567", "freephone", "+818001234567", "0800-123-4567"),
        ("0570-123-456", "unified", "+81570123456", "0570-123-456"),
        ("03-1234-5678", "landline", "+81312345678", "03-1234-5678"),
        ("0312345678", "landline", "+81312345678", "03-1234-5678"),
        ("03(1234)5678", "landline", "+81312345678", "03-1234-5678"),
        ("（06）1234-5678", "landline", "+81612345678", "06-1234-5678"),
        ("+81 (0)3 1234 5678", "landline", "+81312345678", "03-1234-5678"),
        ("+81-3-1234-5678", "landline", "+81312345678", "03-1234-5678"),
        ("045-123-4567", "landline", "+81451234567", "045-123-4567"),
        ("+81 45 123 4567", "landline", "+81451234567", "045-123-4567"),
        ("04-2922-1234", "landline", "+81429221234", "04-2922-1234"),
        ("0422-12-3456", "landline", "+81422123456", "0422-12-3456"),
        ("01267-2-3456", "landline", "+81126723456", "01267-2-3456"),
        ("0451234567", "landline", "+81451234567", None),
        ("045-1234567", "landline", "+81451234567", None),
        ("04-512-34567", "landline", "+81451234567", None),
        ("045-12-34567", "landline", "+81451234567", None),
        ("05-1234-5678", "landline", "+81512345678", None),
        ("012345-6-789", "landline", "+81123456789", None),
        ("0-12345-6789", "landline", "+81123456789", None),
    ],
)
def test_a_japanese_number_is_read_with_its_kind(
    text: str, kind: str, value: str, national: str | None
) -> None:
    found = phone.parse(text)
    assert (found.kind, found.value, found.national) == (kind, value, national)
    assert phone.validate(text).value == value


@pytest.mark.parametrize(
    "text",
    [
        "12345",
        "090-1234-567",
        "0990-123-456",
        "0180-123-456",
        "020-1234-5678",
        "0012345678",
        "0201234567",
        "+82 10 1234 5678",
        "090-1234-567a",
        "+81",
        "",
    ],
)
def test_other_text_is_not_a_japanese_number(text: str) -> None:
    checked = phone.validate(text)
    assert (checked.valid, checked.reason) == (False, "not a Japanese telephone number")
    with pytest.raises(ValueError, match=r"^packs/jp/phone.py: text: .* is not a Japanese"):
        phone.parse(text)


def test_formatting_gives_the_hyphenated_national_form() -> None:
    assert phone.format("+81 90 1234 5678") == "090-1234-5678"
    assert phone.format("+81 45 123 4567") == "045-123-4567"


def test_formatting_a_landline_without_its_area_set_apart_is_refused() -> None:
    with pytest.raises(ValueError, match=r"^packs/jp/phone.py: text: '0451234567' needs its area"):
        phone.format("0451234567")


def test_a_parsed_number_exports_its_fields() -> None:
    assert json_value(phone.parse("090-1234-5678")) == {
        "kind": "mobile",
        "value": "+819012345678",
        "national": "090-1234-5678",
    }


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/jp/phone.py: text: must be a string"):
        phone.validate(9012345678)  # type: ignore[arg-type]
