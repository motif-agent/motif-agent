"""ISO 4217 currencies in use for payments, with their minor units (decimal places)."""

import re
from types import MappingProxyType

from tystio.agent.contracts import Validation

MODULE = "packs/iso20022/currency.py"
MAX_TEXT = 256
SHAPE = re.compile(r"[A-Z]{3}")
WHOLE = 0
CENTS = 2
MILLS = 3
TEN_THOUSANDTHS = 4
MINOR_UNITS: MappingProxyType[str, int] = MappingProxyType(
    dict.fromkeys(
        (
            *("AED", "AFN", "ALL", "AMD", "AOA", "ARS", "AUD", "AWG", "AZN", "BAM", "BBD"),
            *("BDT", "BMD", "BND", "BOB", "BOV", "BRL", "BSD", "BTN", "BWP", "BYN", "BZD"),
            *("CAD", "CDF", "CHE", "CHF", "CHW", "CNY", "COP", "COU", "CRC", "CUP", "CVE"),
            *("CZK", "DKK", "DOP", "DZD", "EGP", "ERN", "ETB", "EUR", "FJD", "FKP", "GBP"),
            *("GEL", "GHS", "GIP", "GMD", "GTQ", "GYD", "HKD", "HNL", "HTG", "HUF", "IDR"),
            *("ILS", "INR", "IRR", "JMD", "KES", "KGS", "KHR", "KPW", "KYD", "KZT", "LAK"),
            *("LBP", "LKR", "LRD", "LSL", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP"),
            *("MRU", "MUR", "MVR", "MWK", "MXN", "MXV", "MYR", "MZN", "NAD", "NGN", "NIO"),
            *("NOK", "NPR", "NZD", "PAB", "PEN", "PGK", "PHP", "PKR", "PLN", "QAR", "RON"),
            *("RSD", "RUB", "SAR", "SBD", "SCR", "SDG", "SEK", "SGD", "SHP", "SLE", "SOS"),
            *("SRD", "SSP", "STN", "SVC", "SYP", "SZL", "THB", "TJS", "TMT", "TOP", "TRY"),
            *("TTD", "TWD", "TZS", "UAH", "USD", "USN", "UYU", "UZS", "VED", "VES", "WST"),
            *("XCD", "XCG", "YER", "ZAR", "ZMW", "ZWG"),
        ),
        CENTS,
    )
    | dict.fromkeys(
        (
            *("BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX"),
            *("UYI", "VND", "VUV", "XAF", "XOF", "XPF"),
        ),
        WHOLE,
    )
    | dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), MILLS)
    | dict.fromkeys(("CLF", "UYW"), TEN_THOUSANDTHS)
)


def validate(code: str) -> Validation:
    """Case and surrounding spaces are ignored; codes without minor units (XAU, XDR) fail."""
    if not isinstance(code, str) or len(code) > MAX_TEXT:
        raise ValueError(f"{MODULE}: code: must be a string of at most {MAX_TEXT} characters")
    value = code.strip()
    value = value.upper() if value.isascii() else value
    if not SHAPE.fullmatch(value):
        return Validation(False, value, "not three letters")
    if value not in MINOR_UNITS:
        return Validation(False, value, f"{value} is not a currency in the minor units table")
    return Validation(True, value)


__all__ = ["MINOR_UNITS", "validate"]
