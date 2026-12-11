import pytest

from motif.agent.core.values import json_value
from motif.packs.us import identifier

EMPLOYER_PREFIXES = {
    *range(1, 7),
    *range(10, 17),
    *range(20, 28),
    *range(30, 49),
    *range(50, 69),
    *range(71, 78),
    *range(80, 89),
    *range(90, 96),
    98,
    99,
}
TAXPAYER_GROUPS = {*range(50, 66), *range(70, 89), *range(90, 93), *range(94, 100)}


@pytest.mark.parametrize(
    ("value", "kind", "standard"),
    [
        ("123-45-6789", "social", "123-45-6789"),
        ("123456789", "social", "123-45-6789"),
        ("123 45 6789", "social", "123-45-6789"),
        ("899-01-0001", "social", "899-01-0001"),
        ("912-70-1234", "taxpayer", "912-70-1234"),
        ("900 50 0000", "taxpayer", "900-50-0000"),
        ("12-3456789", "employer", "12-3456789"),
        ("993456789", "employer", "99-3456789"),
    ],
)
def test_a_well_formed_number_is_valid_in_its_standard_form(
    value: str, kind: identifier.Kind, standard: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.value, checked.reason) == (True, standard, None)


@pytest.mark.parametrize(
    ("value", "kind", "reason"),
    [
        ("000-12-3456", "social", "area 000 is never issued"),
        ("666-12-3456", "social", "area 666 is never issued"),
        ("912-70-1234", "social", "area 912 is never issued"),
        ("123-00-4567", "social", "group 00 is never issued"),
        ("123-45-0000", "social", "serial 0000 is never issued"),
        ("123-45-678", "social", "a Social Security number has 9 digits"),
        ("١٢٣-٤٥-٦٧٨٩", "social", "a Social Security number has 9 digits"),
        ("812-70-1234", "taxpayer", "a taxpayer number begins with 9"),
        ("912-93-1234", "taxpayer", "group 93 is not one in use for taxpayer numbers"),
        ("912-4a-1234", "taxpayer", "a taxpayer number has 9 digits"),
        ("07-1234567", "employer", "prefix 07 is not one the IRS assigns"),
        ("00-1234567", "employer", "prefix 00 is not one the IRS assigns"),
        ("12-345678", "employer", "an employer number has 9 digits"),
    ],
)
def test_a_malformed_number_is_invalid_with_a_reason(
    value: str, kind: identifier.Kind, reason: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.reason) == (False, reason)


def test_every_employer_prefix_and_taxpayer_group_is_checked() -> None:
    for number in range(100):
        two = f"{number:02d}"
        assert identifier.validate(f"{two}-1234567", "employer").valid is (
            number in EMPLOYER_PREFIXES
        )
        assert identifier.validate(f"900-{two}-1234", "taxpayer").valid is (
            number in TAXPAYER_GROUPS
        )


@pytest.mark.parametrize(
    ("value", "kind", "masked"),
    [
        ("123-45-6789", "social", "***-**-6789"),
        ("000000000", "social", "***-**-0000"),
        ("912 70 1234", "taxpayer", "***-**-1234"),
        ("12-3456789", "employer", "**-***6789"),
    ],
)
def test_masking_keeps_only_the_last_four_digits(
    value: str, kind: identifier.Kind, masked: str
) -> None:
    assert identifier.mask(value, kind) == masked


def test_masking_refuses_what_is_not_nine_digits_without_repeating_it() -> None:
    with pytest.raises(
        ValueError, match=r"^packs/us/identifier.py: value: a Social Security number has 9 digits$"
    ):
        identifier.mask("123-45-678", "social")


def test_arguments_are_checked() -> None:
    with pytest.raises(ValueError, match=r"^packs/us/identifier.py: kind: 'passport'"):
        identifier.validate("123456789", "passport")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/us/identifier.py: kind: 'passport'"):
        identifier.mask("123456789", "passport")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"value: must be a string"):
        identifier.validate(123456789, "social")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: must be a string"):
        identifier.detect(None)  # type: ignore[arg-type]


def test_numbers_in_text_are_found_and_checked() -> None:
    text = "SSN 123-45-6789, ITIN 912-70-1234, EIN 12-3456789, typo 666-12-3456"
    found = identifier.detect(text)
    assert [(item.kind, item.value, item.valid) for item in found] == [
        ("social", "123-45-6789", True),
        ("taxpayer", "912-70-1234", True),
        ("employer", "12-3456789", True),
        ("social", "666-12-3456", False),
    ]
    assert all(text[item.start : item.end] == item.value for item in found)
    assert json_value(found[0]) == {
        "kind": "social",
        "value": "123-45-6789",
        "valid": True,
        "start": 4,
        "end": 15,
    }


@pytest.mark.parametrize(
    "text", ["202-555-0123", "2026-12-08", "1-123-45-6789", "123456789", "123-45-67890"]
)
def test_other_numbers_are_not_found(text: str) -> None:
    assert identifier.detect(text) == ()


def test_full_width_digits_are_folded_before_the_check() -> None:
    assert identifier.validate("１２３-４５-６７８９", "social").valid
    assert [item.kind for item in identifier.detect("１２-３４５６７８９")] == ["employer"]


def test_identifier_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        identifier.CHECKS["passport"] = identifier.CHECKS["social"]  # type: ignore[index]


def test_a_full_width_hyphen_separates_like_a_hyphen() -> None:
    checked = identifier.validate("１２３－４５－６７８９", "social")
    assert (checked.valid, checked.value) == (True, "123-45-6789")
    found = identifier.detect("SSN 123－45－6789.")
    assert [(item.kind, item.value) for item in found] == [("social", "123-45-6789")]
