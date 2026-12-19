"""The US terms behind the us pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "Social Security number": "social",
        "Individual Taxpayer Identification Number": "taxpayer",
        "Employer Identification Number": "employer",
        "area number": "area",
        "group number": "group",
        "serial number": "serial",
        "EIN prefix": "prefix",
        "ABA routing transit number": "routing",
        "check digit": "check",
        "telephone number": "phone",
        "NANP area code": "area",
        "central office code": "exchange",
        "line number": "line",
        "country code": "country",
        "ZIP Code": "postal",
    }
)
AVOID = MappingProxyType(
    {
        "ssn": "social",
        "itin": "taxpayer",
        "tin": "taxpayer",
        "ein": "employer",
        "aba": "routing",
        "rtn": "routing",
        "tel": "phone",
        "npa": "area",
        "nxx": "exchange",
        "zip": "postal",
    }
)

__all__ = ["AVOID", "TERMS"]
