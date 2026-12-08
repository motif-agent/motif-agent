"""Personal data patterns for ``pii.mask``: the standard ones and Korean numbers it lacks.

``pii.mask(ctx, text, patterns=PATTERNS)``. The standard patterns already cover Korean mobile
and landline numbers and resident numbers.
"""

from types import MappingProxyType

from motif.agent.blocks.pii import DEFAULT_PATTERNS, Patterns

KOREAN_PATTERNS: Patterns = MappingProxyType(
    {
        "business_number": (r"(?<![\d-])\d{3}-\d{2}-\d{5}(?![\d-])",),
        "corporate_number": (r"(?<![\d-])\d{6}-\d{7}(?![\d-])",),
        "passport_number": (r"(?<![A-Za-z0-9])[MSRGD](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Za-z0-9])",),
        "driver_license": (r"(?<![\d-])(?:1[1-9]|2[0-8])-\d{2}-\d{6}-\d{2}(?![\d-])",),
    }
)
PATTERNS: Patterns = MappingProxyType({**DEFAULT_PATTERNS, **KOREAN_PATTERNS})

__all__ = ["KOREAN_PATTERNS", "PATTERNS"]
