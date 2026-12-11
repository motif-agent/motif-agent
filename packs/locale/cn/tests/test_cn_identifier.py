import random

import pytest

from motif.agent.core.values import json_value
from motif.packs.cn import identifier

RESIDENT_WEIGHTS = [pow(2, 17 - position, 11) for position in range(17)]
CREDIT_CHARACTERS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
CREDIT_WEIGHTS = [pow(3, position, 31) for position in range(17)]


def resident_check(body: str) -> str:
    total = sum(int(digit) * weight for digit, weight in zip(body, RESIDENT_WEIGHTS, strict=True))
    return "10X98765432"[total % 11]


def credit_check(body: str) -> str:
    total = sum(
        CREDIT_CHARACTERS.index(character) * weight
        for character, weight in zip(body, CREDIT_WEIGHTS, strict=True)
    )
    return CREDIT_CHARACTERS[(31 - total % 31) % 31]


@pytest.mark.parametrize(
    ("value", "kind", "standard"),
    [
        ("110101199003071233", "resident", "110101199003071233"),
        ("11010119900307125x", "resident", "11010119900307125X"),
        ("110101 19900307 1233", "resident", "110101199003071233"),
        ("440304200002294568", "resident", "440304200002294568"),
        ("110101202601011112", "resident", "110101202601011112"),
        ("91110108MA01ABCDEN", "credit", "91110108MA01ABCDEN"),
        ("91110108ma01abcden", "credit", "91110108MA01ABCDEN"),
        ("12100000400012345P", "credit", "12100000400012345P"),
        ("52110000123456780X", "credit", "52110000123456780X"),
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
        ("110101199003071234", "resident", "check character does not match"),
        ("110101199002301233", "resident", "birth date 19900230 does not exist"),
        ("110101000001011233", "resident", "birth date 00000101 does not exist"),
        ("11010119900307123", "resident", "a resident number has 17 digits and a check digit or X"),
        (
            "11010119900307123A",
            "resident",
            "a resident number has 17 digits and a check digit or X",
        ),
        (
            "١١٠١٠١١٩٩٠٠٣٠٧١٢٣٣",
            "resident",
            "a resident number has 17 digits and a check digit or X",
        ),
        ("91110108MA01ABCDEM", "credit", "check character does not match"),
        (
            "91110108MA01ABCDEI",
            "credit",
            "a credit code has 18 digits or capital letters other than I, O, S, V and Z",
        ),
        (
            "9111O108MA01ABCDEN",
            "credit",
            "a credit code has 18 digits or capital letters other than I, O, S, V and Z",
        ),
    ],
)
def test_a_malformed_number_is_invalid_with_a_reason(
    value: str, kind: identifier.Kind, reason: str
) -> None:
    checked = identifier.validate(value, kind)
    assert (checked.valid, checked.reason) == (False, reason)


def test_every_check_character_is_computed() -> None:
    generator = random.Random(7)
    for _ in range(200):
        year, month, day = (generator.randrange(*span) for span in ((1900, 2026), (1, 13), (1, 29)))
        birth = f"{year}{month:02d}{day:02d}"
        body = f"{generator.randrange(110000, 660000)}{birth}{generator.randrange(1000):03d}"
        good = body + resident_check(body)
        bad = body + ("0" if resident_check(body) == "X" else "X")
        assert identifier.validate(good, "resident").valid
        assert not identifier.validate(bad, "resident").valid
        code = "".join(generator.choice(CREDIT_CHARACTERS) for _ in range(17))
        code = code[:2] + f"{generator.randrange(1000000):06d}" + code[8:]
        right = credit_check(code)
        wrong = CREDIT_CHARACTERS[(CREDIT_CHARACTERS.index(right) + 1) % 31]
        assert identifier.validate(code + right, "credit").valid
        assert not identifier.validate(code + wrong, "credit").valid


@pytest.mark.parametrize(
    ("value", "kind", "masked"),
    [
        ("11010119900307125X", "resident", "**************125X"),
        ("110101 19900307 1234", "resident", "**************1234"),
        ("91110108MA01ABCDEN", "credit", "**************CDEN"),
    ],
)
def test_masking_keeps_only_the_last_four_characters(
    value: str, kind: identifier.Kind, masked: str
) -> None:
    assert identifier.mask(value, kind) == masked


def test_masking_refuses_what_is_not_shaped_like_the_kind_without_repeating_it() -> None:
    with pytest.raises(ValueError, match=r"^packs/cn/identifier.py: value: a resident number has"):
        identifier.mask("1101011990", "resident")
    with pytest.raises(ValueError, match=r"^packs/cn/identifier.py: value: a credit code has"):
        identifier.mask("91110108MA01ABCDEI", "credit")


def test_arguments_are_checked() -> None:
    with pytest.raises(ValueError, match=r"^packs/cn/identifier.py: kind: 'passport'"):
        identifier.validate("E12345678", "passport")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"^packs/cn/identifier.py: kind: 'passport'"):
        identifier.mask("E12345678", "passport")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"value: must be a string"):
        identifier.validate(110101199003071233, "resident")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"value: longer than 256 characters"):
        identifier.mask("1" * 257, "resident")
    with pytest.raises(ValueError, match=r"text: must be a string"):
        identifier.detect(None)  # type: ignore[arg-type]


def test_numbers_in_text_are_found_and_checked() -> None:
    text = "身份证 110101199003071233，代码 91110108MA01ABCDEN，错字 110101199003071234"
    found = identifier.detect(text)
    assert [(item.kind, item.value, item.valid) for item in found] == [
        ("resident", "110101199003071233", True),
        ("credit", "91110108MA01ABCDEN", True),
        ("resident", "110101199003071234", False),
    ]
    assert all(text[item.start : item.end] == item.value for item in found)
    assert json_value(found[0]) == {
        "kind": "resident",
        "value": "110101199003071233",
        "valid": True,
        "start": 4,
        "end": 22,
    }


def test_a_lower_case_x_is_found_and_given_as_capital() -> None:
    found = identifier.detect("号码11010119900307125x。")
    assert [(item.kind, item.value, item.valid, item.start) for item in found] == [
        ("resident", "11010119900307125X", True, 2)
    ]


@pytest.mark.parametrize(
    "text",
    ["13812345678", "1101011990030712331", "A110101199003071233", "order 2026-12-08", ""],
)
def test_other_runs_are_not_found(text: str) -> None:
    assert identifier.detect(text) == ()


def test_a_run_valid_as_resident_and_as_credit_is_given_as_both() -> None:
    found = identifier.detect("号码 110101199003070396")
    assert [(item.kind, item.valid, item.start) for item in found] == [
        ("resident", True, 3),
        ("credit", True, 3),
    ]


def test_a_run_valid_only_as_credit_is_given_as_credit() -> None:
    assert not identifier.validate("52110000123456780X", "resident").valid
    found = identifier.detect("代码 52110000123456780X")
    assert [(item.kind, item.valid) for item in found] == [("credit", True)]


def test_full_width_digits_are_folded_before_the_check() -> None:
    assert identifier.validate("１１０１０１１９９００３０７１２３３", "resident").valid
    assert [item.valid for item in identifier.detect("１１０１０１１９９００３０７１２３３")] == [
        True
    ]


def test_identifier_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        identifier.CHECKS["passport"] = identifier.CHECKS["credit"]  # type: ignore[index]


def test_a_full_width_hyphen_separates_like_a_hyphen() -> None:
    checked = identifier.validate("110101－19900307－1233", "resident")
    assert (checked.valid, checked.value) == (True, "110101199003071233")
