"""Personal data patterns for ``pii.mask``: Korean numbers on top of the global ones.

``pii.mask(ctx, text, patterns=PATTERNS)``. ``pii.mask`` still masks Korean phone and
resident numbers by default, as it did before packs; ``PATTERNS`` is their public home.
"""

from types import MappingProxyType

from motif.agent.blocks.pii import DEFAULT_PATTERNS, GLOBAL_PATTERNS, Patterns

# The first three are the standard default's own, shared rather than copied, until 1.0.
KOREAN_PATTERNS: Patterns = MappingProxyType(
    {
        "mobile_phone": DEFAULT_PATTERNS["mobile_phone"],
        "resident_number": DEFAULT_PATTERNS["resident_number"],
        "landline_phone": DEFAULT_PATTERNS["landline_phone"],
        "business_number": (r"(?<![\d-])\d{3}-\d{2}-\d{5}(?![\d-])",),
        "corporate_number": (r"(?<![\d-])\d{6}-\d{7}(?![\d-])",),
        "passport_number": (r"(?<![A-Za-z0-9])[MSRGD](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Za-z0-9])",),
        "driver_license": (r"(?<![\d-])(?:1[1-9]|2[0-8])-\d{2}-\d{6}-\d{2}(?![\d-])",),
    }
)
PATTERNS: Patterns = MappingProxyType({**GLOBAL_PATTERNS, **KOREAN_PATTERNS})

__all__ = ["KOREAN_PATTERNS", "PATTERNS"]
