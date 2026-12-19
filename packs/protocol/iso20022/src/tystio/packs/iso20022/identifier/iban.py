"""IBAN (ISO 13616): country, length from the IBAN registry, and MOD 97-10 check digits."""

import re
from types import MappingProxyType

from tystio.agent.contracts import Validation
from tystio.packs.iso20022.identifier._check import compact, remainder

MODULE = "packs/iso20022/identifier/iban.py"
SHAPE = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{1,30}")
COUNTRY = 2
CHECKED = 4
VALID_REMAINDER = 1
LENGTHS: MappingProxyType[str, int] = MappingProxyType(
    dict.fromkeys(("NO",), 15)
    | dict.fromkeys(("BE",), 16)
    | dict.fromkeys(("DK", "FI", "FK", "FO", "GL", "NL", "SD"), 18)
    | dict.fromkeys(("MK", "SI"), 19)
    | dict.fromkeys(("AT", "BA", "EE", "KZ", "LT", "LU", "MN", "XK"), 20)
    | dict.fromkeys(("CH", "HR", "LI", "LV"), 21)
    | dict.fromkeys(("BG", "BH", "CR", "DE", "GB", "GE", "IE", "ME", "RS", "VA"), 22)
    | dict.fromkeys(("AE", "GI", "IL", "IQ", "OM", "SO", "TL"), 23)
    | dict.fromkeys(("AD", "CZ", "ES", "MD", "PK", "RO", "SA", "SE", "SK", "TN", "VG"), 24)
    | dict.fromkeys(("LY", "PT", "ST"), 25)
    | dict.fromkeys(("IS", "TR"), 26)
    | dict.fromkeys(("BI", "DJ", "FR", "GR", "IT", "MC", "MR", "SM"), 27)
    | dict.fromkeys(("AL", "AZ", "BY", "CY", "DO", "GT", "HN", "HU", "LB", "NI", "PL", "SV"), 28)
    | dict.fromkeys(("BR", "EG", "PS", "QA", "UA"), 29)
    | dict.fromkeys(("JO", "KW", "MU", "YE"), 30)
    | dict.fromkeys(("MT", "SC"), 31)
    | dict.fromkeys(("LC",), 32)
    | dict.fromkeys(("RU",), 33)
)


def validate(value: str) -> Validation:
    """Spaces and case are ignored; a valid value is given back in electronic form, no spaces."""
    iban = compact(MODULE, value)
    if not SHAPE.fullmatch(iban):
        return Validation(False, iban, "not two letters, two digits and up to 30 letters or digits")
    country = iban[:COUNTRY]
    length = LENGTHS.get(country)
    if length is None:
        return Validation(False, iban, f"{country} is not a country in the IBAN registry")
    if len(iban) != length:
        return Validation(False, iban, f"an IBAN of {country} has {length} characters")
    if remainder(iban[CHECKED:] + iban[:CHECKED]) != VALID_REMAINDER:
        return Validation(False, iban, "check digits do not match")
    return Validation(True, iban)


__all__ = ["LENGTHS", "validate"]
