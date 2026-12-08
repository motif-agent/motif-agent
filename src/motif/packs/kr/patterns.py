"""Personal data patterns for ``pii.mask``: Korean numbers on top of the standard ones.

``pii.mask(ctx, text, patterns=PATTERNS)``. The standard ``pii.mask`` masks only what holds in
every country (e-mail addresses and card numbers); Korean phone, resident, business,
corporate, passport and driver's license numbers come from here.
"""

from types import MappingProxyType

from motif.agent.blocks.pii import DEFAULT_PATTERNS, Patterns

# Resident numbers come before corporate numbers: 900101-1234567 reads as both, and the
# first kind listed names a match that two kinds find.
KOREAN_PATTERNS: Patterns = MappingProxyType(
    {
        "mobile_phone": (
            r"(?<!\d)(?:\+82[-.\s]?1[016789]|01[016789])[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)",
        ),
        "resident_number": (
            r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[-\s]?[1-8]\d{6}(?!\d)",
        ),
        "landline_phone": (
            r"(?<!\d)(?:\+82[-.\s]?|0)(?:2|[3-6][1-5]|70)[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)",
        ),
        "business_number": (r"(?<![\d-])\d{3}-\d{2}-\d{5}(?![\d-])",),
        "corporate_number": (r"(?<![\d-])\d{6}-\d{7}(?![\d-])",),
        "passport_number": (r"(?<![A-Za-z0-9])[MSRGD](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Za-z0-9])",),
        "driver_license": (r"(?<![\d-])(?:1[1-9]|2[0-8])-\d{2}-\d{6}-\d{2}(?![\d-])",),
    }
)
PATTERNS: Patterns = MappingProxyType({**DEFAULT_PATTERNS, **KOREAN_PATTERNS})

__all__ = ["KOREAN_PATTERNS", "PATTERNS"]
