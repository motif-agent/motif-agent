import random

import pytest

from motif.agent.core.values import json_value
from motif.packs.kr import identifier

BUSINESS_WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)


def business_check(body: str) -> str:
    total = sum(int(digit) * weight for digit, weight in zip(body, BUSINESS_WEIGHTS, strict=True))
    total += int(body[8]) * 5 // 10
    return str((10 - total % 10) % 10)


@pytest.mark.parametrize(
    ("value", "kind", "standard"),
    [
        ("124-81-00998", "business", "124-81-00998"),
        ("1248100998", "business", "124-81-00998"),
        ("130111-0006246", "corporate", "130111-0006246"),
        ("1301110006246", "corporate", "130111-0006246"),
        ("900101-1234567", "resident", "900101-1234567"),
        ("040229 4123456", "resident", "040229-4123456"),
        ("900101-5234567", "resident", "900101-5234567"),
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
        ("124-81-00997", "business", "check digit does not match"),
        ("130111-0006247", "corporate", "check digit does not match"),
        ("901301-1234567", "resident", "birth date 901301 does not exist"),
        ("060229-3123456", "resident", "birth date 060229 does not exist"),
        ("900101-9234567", "resident", "gender digit 9 is not one in use"),
        ("12-34", "business", "a business number has 10 digits"),
        ("١٢٤-81-00998", "business", "a business number has 10 digits"),
        ("abcdefghij", "business", "a business number has 10 digits"),
    ],
)
def test_a_malformed_number_is_invalid_with_a_reason(
    value: str, kind: identifier.Kind, reason: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.reason) == (False, reason)


def test_every_business_check_digit_is_computed() -> None:
    generator = random.Random(7)
    for _ in range(200):
        body = "".join(generator.choice("0123456789") for _ in range(9))
        good = body + business_check(body)
        bad = body + str((int(business_check(body)) + 1) % 10)
        assert identifier.validate(good, "business").valid
        assert not identifier.validate(bad, "business").valid


def test_arguments_are_checked() -> None:
    with pytest.raises(ValueError, match=r"^packs/kr/identifier.py: kind: 'passport'"):
        identifier.validate("M12345678", "passport")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"value: must be a string"):
        identifier.validate(1248100998, "business")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"text: must be a string"):
        identifier.detect(None)  # type: ignore[arg-type]


def test_numbers_in_text_are_found_and_checked() -> None:
    text = "사업자 124-81-00998, 법인 130111-0006246, 주민 900101-1234567, 오타 124-81-00997"
    found = identifier.detect(text)
    assert [(item.kind, item.value, item.valid) for item in found] == [
        ("business", "124-81-00998", True),
        ("corporate", "130111-0006246", True),
        ("resident", "900101-1234567", True),
        ("business", "124-81-00997", False),
    ]
    assert all(text[item.start : item.end] == item.value for item in found)
    assert json_value(found[0]) == {
        "kind": "business",
        "value": "124-81-00998",
        "valid": True,
        "start": 4,
        "end": 16,
    }


@pytest.mark.parametrize("text", ["010-1234-5678", "2026-12-08", "1-124-81-00998", "1248100998"])
def test_other_numbers_are_not_found(text: str) -> None:
    assert identifier.detect(text) == ()


def test_a_number_valid_as_resident_and_as_corporate_is_given_as_both() -> None:
    found = identifier.detect("번호 110111-2345670")
    assert [(item.kind, item.value, item.valid, item.start) for item in found] == [
        ("resident", "110111-2345670", True, 3),
        ("corporate", "110111-2345670", True, 3),
    ]
    assert [item.kind for item in identifier.detect("110111-2345671")] == ["resident"]


def test_a_birth_date_in_the_future_is_not_refused_without_a_clock() -> None:
    assert identifier.validate("991231-3000000", "resident").valid


def test_identifier_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        identifier.CENTURIES["9"] = 1800  # type: ignore[index]
    with pytest.raises(TypeError):
        identifier.CHECKS["passport"] = identifier.CHECKS["business"]  # type: ignore[index]


def test_full_width_digits_are_folded_before_the_check_digit() -> None:
    assert identifier.validate("１２４-８１-００９９８", "business").valid
    assert not identifier.validate("١٢٤-٨١-٠٠٩٩٨", "business").valid


def test_a_number_valid_only_as_corporate_is_given_as_corporate() -> None:
    assert not identifier.validate("134811-1002344", "resident").valid
    found = identifier.detect("법인등록번호 134811-1002344")
    assert [(item.kind, item.value, item.valid, item.start) for item in found] == [
        ("corporate", "134811-1002344", True, 7)
    ]
    neither = identifier.detect("134811-1002345")
    assert [(item.kind, item.valid) for item in neither] == [("resident", False)]


@pytest.mark.parametrize(
    ("value", "kind", "standard"),
    [
        ("１２４－８１－００９９８", "business", "124-81-00998"),
        ("124 - 81 - 00998", "business", "124-81-00998"),
        ("１３４８１１－１００２３４４", "corporate", "134811-1002344"),
    ],
)
def test_a_full_width_or_spaced_hyphen_separates_like_a_hyphen(
    value: str, kind: identifier.Kind, standard: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.value) == (True, standard)


def test_a_full_width_hyphen_separates_a_number_in_text() -> None:
    found = identifier.detect("번호 １２４－８１－００９９８, 끝")
    assert [(item.kind, item.value, item.valid) for item in found] == [
        ("business", "124-81-00998", True)
    ]
