"""US kinds come first; unseparated nine-digit runs are left alone: routing numbers look alike."""

from types import MappingProxyType

from motif.agent.packkit import DEFAULT_PII_PATTERNS, PiiPatterns

GAP = r"(?:\s{0,3}[-.－]\s{0,3}|\s{0,3})"
TAXPAYER_GROUPS = r"(?:5[0-9]|6[0-5]|7[0-9]|8[0-8]|9[0-24-9])"
US_PATTERNS: PiiPatterns = MappingProxyType(
    {
        "social_security_number": (
            r"(?<![0-9-－])(?!000|666|9)[0-9]{3}([-－ ])(?!00)[0-9]{2}\1(?!0000)[0-9]{4}"
            r"(?![0-9-－])",
        ),
        "taxpayer_number": (
            rf"(?<![0-9-－])9[0-9]{{2}}([-－ ]){TAXPAYER_GROUPS}\1[0-9]{{4}}(?![0-9-－])",
        ),
        "employer_number": (r"(?<![0-9-－])[0-9]{2}[-－][0-9]{7}(?![0-9-－])",),
        "phone_number": (
            rf"(?<![0-9])(?:\+?1{GAP})?(?:[(（][2-9][0-9]{{2}}[)）]|[2-9][0-9]{{2}}){GAP}"
            rf"[2-9][0-9]{{2}}{GAP}[0-9]{{4}}(?![0-9])",
        ),
    }
)
PATTERNS: PiiPatterns = MappingProxyType({**US_PATTERNS, **DEFAULT_PII_PATTERNS})

__all__ = ["PATTERNS", "US_PATTERNS"]
