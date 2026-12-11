import random

import pytest

from motif.agent.core.values import json_value
from motif.packs.jp import identifier

INDIVIDUAL_WEIGHTS = (6, 5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def individual_check(body: str) -> str:
    """Weights 6,5,4,3,2,7,6,5,4,3,2 from the left; 11 minus the remainder, 0 for 0 or 1."""
    remainder = sum(int(d) * w for d, w in zip(body, INDIVIDUAL_WEIGHTS, strict=True)) % 11
    return "0" if remainder <= 1 else str(11 - remainder)


def corporate_check(body: str) -> str:
    """Odd places from the right weigh 1 and even places 2; 9 minus the sum mod 9."""
    total = sum(int(d) * (2 if (12 - i) % 2 == 0 else 1) for i, d in enumerate(body))
    return str(9 - total % 9)


@pytest.mark.parametrize(
    ("value", "kind", "standard"),
    [
        ("123456789018", "individual", "1234 5678 9018"),
        ("1234-5678-9018", "individual", "1234 5678 9018"),
        ("1234 5678 9018", "individual", "1234 5678 9018"),
        ("１２３４５６７８９０１８", "individual", "1234 5678 9018"),
        ("000000000000", "individual", "0000 0000 0000"),
        ("7000012050002", "corporate", "7000012050002"),
        ("7-0000-1205-0002", "corporate", "7000012050002"),
    ],
)
def test_a_number_with_a_matching_check_digit_is_valid_in_its_standard_form(
    value: str, kind: identifier.Kind, standard: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.value, checked.reason) == (True, standard, None)


@pytest.mark.parametrize(
    ("value", "kind", "reason"),
    [
        ("123456789012", "individual", "check digit does not match"),
        ("7000012050003", "corporate", "check digit does not match"),
        ("0000012050002", "corporate", "check digit does not match"),
        ("1234", "individual", "an individual number has 12 digits"),
        ("7000012050002", "individual", "an individual number has 12 digits"),
        ("123456789018", "corporate", "a corporate number has 13 digits"),
        ("١٢٣٤٥٦٧٨٩٠١٨", "individual", "an individual number has 12 digits"),
        ("abcdefghijkl", "individual", "an individual number has 12 digits"),
    ],
)
def test_a_malformed_number_is_invalid_with_a_reason(
    value: str, kind: identifier.Kind, reason: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.reason) == (False, reason)


def test_every_check_digit_follows_the_published_rule() -> None:
    generator = random.Random(81)
    for _ in range(300):
        body = "".join(generator.choice("0123456789") for _ in range(12))
        individual = body[:11] + individual_check(body[:11])
        corporate = corporate_check(body) + body
        assert identifier.validate(individual, "individual").valid
        assert identifier.validate(corporate, "corporate").valid
        wrong = str((int(individual[-1]) + 1) % 10)
        assert not identifier.validate(individual[:-1] + wrong, "individual").valid


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError, match=r"^packs/jp/identifier.py: kind: 'resident' must be one"):
        identifier.validate("123456789018", "resident")  # type: ignore[arg-type]


def test_only_text_is_validated() -> None:
    with pytest.raises(ValueError, match=r"^packs/jp/identifier.py: value: must be a string"):
        identifier.validate(123456789018, "individual")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "kind", "masked"),
    [
        ("123456789018", "individual", "**** **** 9018"),
        ("1234-5678-9012", "individual", "**** **** 9012"),
        ("7000012050002", "corporate", "*********0002"),
    ],
)
def test_masking_keeps_the_last_four_digits(value: str, kind: identifier.Kind, masked: str) -> None:
    assert identifier.mask(value, kind) == masked


def test_masking_refuses_a_value_of_the_wrong_length() -> None:
    with pytest.raises(ValueError, match=r"^packs/jp/identifier.py: value: an individual number"):
        identifier.mask("1234", "individual")


def test_detection_reports_grouped_numbers_and_unseparated_ones_that_pass() -> None:
    text = "番号 1234 5678 9018、誤り 1234-5678-9012、注文 123456789012、法人 7000012050002"
    found = identifier.detect(text)
    assert [(item.kind, item.value, item.valid) for item in found] == [
        ("individual", "1234 5678 9018", True),
        ("individual", "1234 5678 9012", False),
        ("corporate", "7000012050002", True),
    ]
    assert text[found[0].start : found[0].end] == "1234 5678 9018"
    assert json_value(found[2]) == {
        "kind": "corporate",
        "value": "7000012050002",
        "valid": True,
        "start": 55,
        "end": 68,
    }


@pytest.mark.parametrize(
    "text",
    [
        "1234-5678 9018",
        "1234-5678-9018-3456",
        "12345678901234",
        "0000012050002",
    ],
)
def test_detection_skips_runs_that_are_not_these_numbers(text: str) -> None:
    assert identifier.detect(text) == ()


def test_a_full_width_hyphen_separates_like_a_hyphen() -> None:
    checked = identifier.validate("１２３４－５６７８－９０１８", "individual")
    assert (checked.valid, checked.value) == (True, "1234 5678 9018")
    found = identifier.detect("番号 １２３４－５６７８－９０１８")
    assert [(item.value, item.valid) for item in found] == [("1234 5678 9018", True)]
