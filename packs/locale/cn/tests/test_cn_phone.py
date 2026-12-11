import pytest

from motif.agent.core.values import json_value
from motif.packs.cn import phone


@pytest.mark.parametrize(
    ("text", "domestic", "international"),
    [
        ("138 1234 5678", "138 1234 5678", "+86 138 1234 5678"),
        ("13812345678", "138 1234 5678", "+86 138 1234 5678"),
        ("+86 138-1234-5678", "138 1234 5678", "+86 138 1234 5678"),
        ("0086 199 1234 5678", "199 1234 5678", "+86 199 1234 5678"),
        ("+86 0138 1234 5678", "138 1234 5678", "+86 138 1234 5678"),
        ("010-62345678", "010 6234 5678", "+86 10 6234 5678"),
        ("(010) 6234 5678", "010 6234 5678", "+86 10 6234 5678"),
        ("+86 10 6234 5678", "010 6234 5678", "+86 10 6234 5678"),
        ("+86 (0)21 6234 5678", "021 6234 5678", "+86 21 6234 5678"),
        ("0755-2345-6789", "0755 2345 6789", "+86 755 2345 6789"),
        ("0571 823 4567", "0571 823 4567", "+86 571 823 4567"),
        ("008657182345678", "0571 8234 5678", "+86 571 8234 5678"),
        ("１３８ １２３４ ５６７８", "138 1234 5678", "+86 138 1234 5678"),
    ],
)
def test_a_chinese_number_is_given_in_its_domestic_and_international_forms(
    text: str, domestic: str, international: str
) -> None:
    assert phone.validate(text).value == domestic
    assert phone.format(text) == domestic
    assert phone.format(text, international=True) == international


@pytest.mark.parametrize(
    "text",
    [
        "128 1234 5678",
        "138 1234 567",
        "010 1234 5678",
        "010 623 4567",
        "026 6234 5678",
        "0755 123 456",
        "+82 10 1234 5678",
        "+86",
        "١٣٨١٢٣٤٥٦٧٨",
        "abc",
        "",
    ],
)
def test_anything_else_is_refused(text: str) -> None:
    checked = phone.validate(text)
    assert (checked.valid, checked.reason) == (False, "not a Chinese telephone number")
    with pytest.raises(
        ValueError, match=r"^packs/cn/phone.py: text: .* is not a Chinese telephone"
    ):
        phone.parse(text)
    with pytest.raises(ValueError, match=r"is not a Chinese telephone number"):
        phone.format(text)


def test_a_number_is_read_into_its_parts() -> None:
    assert json_value(phone.parse("138 1234 5678")) == {
        "kind": "mobile",
        "area": None,
        "number": "13812345678",
        "value": "+8613812345678",
    }
    landline = phone.parse("+86 755 2345 6789")
    assert (landline.kind, landline.area, landline.number, landline.value) == (
        "landline",
        "0755",
        "23456789",
        "+8675523456789",
    )


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        phone.validate(13812345678)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: longer than 256 characters"):
        phone.parse("1" * 257)


@pytest.mark.parametrize(
    ("text", "domestic"),
    [
        ("０１０－６２３４５６７８", "010 6234 5678"),
        ("（010）62345678", "010 6234 5678"),
        ("１３８－１２３４－５６７８", "138 1234 5678"),
    ],
)
def test_full_width_hyphens_and_brackets_separate_like_ascii_ones(text: str, domestic: str) -> None:
    checked = phone.validate(text)
    assert (checked.valid, checked.value) == (True, domestic)
