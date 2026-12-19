import pytest

from tystio.agent.contracts import Validation
from tystio.packs.iso20022.identifier import bic, iban, lei


@pytest.mark.parametrize(
    ("given", "value"),
    [
        ("DE89370400440532013000", "DE89370400440532013000"),
        ("GB82 WEST 1234 5698 7654 32", "GB82WEST12345698765432"),
        ("fr14 2004 1010 0505 0001 3m02 606", "FR1420041010050500013M02606"),
        ("NL91ABNA0417164300", "NL91ABNA0417164300"),
        ("CH9300762011623852957", "CH9300762011623852957"),
    ],
)
def test_published_example_ibans_pass_in_electronic_form(given: str, value: str) -> None:
    assert iban.validate(given) == Validation(True, value)


@pytest.mark.parametrize(
    ("given", "reason"),
    [
        ("DE88370400440532013000", "check digits do not match"),
        ("DE8937040044053201300", "an IBAN of DE has 22 characters"),
        ("ZZ89370400440532013000", "ZZ is not a country in the IBAN registry"),
        ("D189370400440532013000", "not two letters, two digits and up to 30 letters or digits"),
        ("", "not two letters, two digits and up to 30 letters or digits"),
        (
            "DE89 3704 0044 0532 0130 0ß",
            "not two letters, two digits and up to 30 letters or digits",
        ),
    ],
)
def test_wrong_ibans_fail_with_a_reason(given: str, reason: str) -> None:
    result = iban.validate(given)
    assert (result.valid, result.reason) == (False, reason)


def test_the_registry_lengths_are_read_only_and_cover_the_euro_area() -> None:
    assert (iban.LENGTHS["DE"], iban.LENGTHS["NO"], iban.LENGTHS["RU"]) == (22, 15, 33)
    with pytest.raises(TypeError):
        iban.LENGTHS["XX"] = 1  # type: ignore[index]


@pytest.mark.parametrize("given", ["COBADEFFXXX", "NWBKGB2L", "deut de ff", "BOFAUS3NXXX"])
def test_bics_of_eight_or_eleven_characters_pass(given: str) -> None:
    result = bic.validate(given)
    assert (result.valid, result.value) == (True, given.replace(" ", "").upper())


@pytest.mark.parametrize("given", ["COBADEFFXX", "COBA1EFF", "COBADEFF-XX", "C0BAD3FF"])
def test_bics_of_the_wrong_shape_fail(given: str) -> None:
    result = bic.validate(given)
    assert not result.valid
    assert result.reason == (
        "not 4 letters or digits, a 2-letter country, 2 more and an optional branch"
    )


@pytest.mark.parametrize(
    "given", ["529900T8BM49AURSDO55", "506700GE1G29325QX363", "5493001kjtiigc8y1r12"]
)
def test_published_leis_pass(given: str) -> None:
    assert lei.validate(given) == Validation(True, given.upper())


@pytest.mark.parametrize(
    ("given", "reason"),
    [
        ("529900T8BM49AURSDO56", "check digits do not match"),
        ("529900T8BM49AURSDO5", "not 18 letters or digits and two check digits"),
        ("529900T8BM49AURSDOX5", "not 18 letters or digits and two check digits"),
    ],
)
def test_wrong_leis_fail_with_a_reason(given: str, reason: str) -> None:
    assert lei.validate(given) == Validation(False, given, reason)


def test_identifier_inputs_must_be_short_text() -> None:
    with pytest.raises(ValueError, match="^packs/iso20022/identifier/iban.py: value: must be a"):
        iban.validate(22)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="^packs/iso20022/identifier/lei.py: value: longer than"):
        lei.validate("A" * 257)
