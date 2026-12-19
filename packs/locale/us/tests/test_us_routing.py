import random

import pytest

from tystio.packs.us import routing

WEIGHTS = (3, 7, 1, 3, 7, 1, 3, 7)
PREFIXES = {*range(1, 13), *range(21, 33), *range(61, 73), 80}


def check_digit(body: str) -> str:
    return str(-sum(int(digit) * weight for digit, weight in zip(body, WEIGHTS, strict=True)) % 10)


@pytest.mark.parametrize(
    ("value", "standard"),
    [
        ("123456780", "123456780"),
        ("3210-7654-8", "321076548"),
        ("610000018", "610000018"),
        ("800000006", "800000006"),
        ("１２３４５６７８０", "123456780"),
        ("011000015", "011000015"),
        ("３２１０－７６５４－８", "321076548"),
    ],
)
def test_a_routing_number_with_its_check_digit_is_valid(value: str, standard: str) -> None:
    checked = routing.validate(value)
    assert (checked.valid, checked.value, checked.reason) == (True, standard, None)


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("123456781", "check digit does not match"),
        ("130000006", "prefix 13 is not a routing symbol"),
        ("000000000", "prefix 00 is not a routing symbol"),
        ("00-0000-000", "prefix 00 is not a routing symbol"),
        ("005260188", "prefix 00 is not a routing symbol"),
        ("900000002", "prefix 90 is not a routing symbol"),
        ("12345678", "a routing number has 9 digits"),
        ("12345678a", "a routing number has 9 digits"),
        ("١٢٣٤٥٦٧٨٠", "a routing number has 9 digits"),
    ],
)
def test_a_malformed_routing_number_is_invalid_with_a_reason(value: str, reason: str) -> None:
    checked = routing.validate(value)
    assert (checked.valid, checked.reason) == (False, reason)


def test_every_check_digit_and_prefix_is_computed() -> None:
    generator = random.Random(7)
    for prefix in range(100):
        body = f"{prefix:02d}" + "".join(generator.choice("0123456789") for _ in range(6))
        good = body + check_digit(body)
        bad = body + str((int(check_digit(body)) + 1) % 10)
        assert routing.validate(good).valid is (prefix in PREFIXES)
        assert not routing.validate(bad).valid


def test_only_text_is_read() -> None:
    with pytest.raises(ValueError, match=r"^packs/us/routing.py: value: must be a string"):
        routing.validate(123456780)  # type: ignore[arg-type]
