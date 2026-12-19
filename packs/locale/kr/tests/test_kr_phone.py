import pytest

from tystio.packs.kr import phone


@pytest.mark.parametrize(
    ("text", "standard"),
    [
        ("010-1234-5678", "010-1234-5678"),
        ("01012345678", "010-1234-5678"),
        ("010.1234.5678", "010-1234-5678"),
        ("+82 10-1234-5678", "010-1234-5678"),
        ("+82-010-1234-5678", "010-1234-5678"),
        ("0082 10 1234 5678", "010-1234-5678"),
        ("011-123-4567", "011-123-4567"),
        ("(02) 123-4567", "02-123-4567"),
        ("02-1234-5678", "02-1234-5678"),
        ("+82 2 1234 5678", "02-1234-5678"),
        ("0311234567", "031-123-4567"),
        ("044-1234-5678", "044-1234-5678"),
        ("064-123-4567", "064-123-4567"),
        ("070-1234-5678", "070-1234-5678"),
        ("080-123-4567", "080-123-4567"),
        ("1588-1234", "1588-1234"),
        ("16441234", "1644-1234"),
        ("0507-1234-5678", "0507-1234-5678"),
        ("0505-123-4567", "0505-123-4567"),
        ("05021234567", "0502-123-4567"),
        ("060-123-4567", "060-123-4567"),
        ("060-1234-5678", "060-1234-5678"),
        ("010 - 1234 - 5678", "010-1234-5678"),
    ],
)
def test_a_korean_number_is_given_in_its_hyphenated_form(text: str, standard: str) -> None:
    assert phone.normalize(text) == standard
    assert phone.validate(text).valid


@pytest.mark.parametrize(
    "text",
    [
        "010-123-4567",
        "02-12-3456",
        "065-123-4567",
        "0509-1234-5678",
        "0507-12-3456",
        "123",
        "abc",
        "+1 212 555 0100",
        "",
    ],
)
def test_anything_else_is_refused(text: str) -> None:
    checked = phone.validate(text)
    assert (checked.valid, checked.reason) == (False, "not a Korean telephone number")
    with pytest.raises(ValueError, match=r"^packs/kr/phone.py: text: .* is not a Korean telephone"):
        phone.normalize(text)


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"text: must be a string"):
        phone.validate(1012345678)  # type: ignore[arg-type]


def test_prefixes_are_read_only() -> None:
    with pytest.raises(TypeError):
        phone.PREFIXES["099"] = (8,)  # type: ignore[index]


def test_full_width_digits_are_folded_and_other_scripts_are_not_numbers() -> None:
    assert phone.normalize("０１０-１２３４-５６７８") == "010-1234-5678"
    assert not phone.validate("٠١٠-١٢٣٤-٥٦٧٨").valid


@pytest.mark.parametrize(
    ("text", "standard"),
    [
        ("１５８８－１２３４", "1588-1234"),
        ("０１０－１２３４－５６７８", "010-1234-5678"),
        ("（02）123-4567", "02-123-4567"),
    ],
)
def test_full_width_hyphens_and_brackets_separate_like_ascii_ones(text: str, standard: str) -> None:
    assert phone.normalize(text) == standard
