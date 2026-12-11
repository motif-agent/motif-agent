"""Japanese kinds come first so they win ties; 法人番号 are public and are not masked."""

from types import MappingProxyType

from motif.agent.packkit import DEFAULT_PII_PATTERNS, PiiPatterns

GAP = r"(?:\s{0,3}[-.－]\s{0,3}|\s{0,3})"
SPLIT = r"(?:\s{0,3}[-.－]\s{0,3}|\s{1,3})"
WIDER_AREAS = tuple(
    rf"[1-9][1-9][0-9]{{{size - 2}}}{SPLIT}[0-9]{{{5 - size}}}{SPLIT}" for size in (2, 3, 4)
)
LOCAL = "|".join((rf"[36]{GAP}[0-9]{{4}}{GAP}", rf"4{SPLIT}[0-9]{{4}}{SPLIT}", *WIDER_AREAS))
JAPANESE_PATTERNS: PiiPatterns = MappingProxyType(
    {
        "individual_number": (r"(?<![0-9-－])[0-9]{4}([-－ ]?)[0-9]{4}\1[0-9]{4}(?![0-9-－])",),
        "mobile_phone": (
            rf"(?<![0-9])(?:\+81{GAP}[789]0|0[789]0){GAP}[0-9]{{4}}{GAP}[0-9]{{4}}(?![0-9])",
        ),
        "landline_phone": (
            rf"(?<![0-9])(?:\+81{GAP}|0)(?:{LOCAL})[0-9]{{4}}(?![0-9])",
            rf"(?<![0-9])(?:\+81{GAP}50|050){GAP}[0-9]{{4}}{GAP}[0-9]{{4}}(?![0-9])",
        ),
    }
)
PATTERNS: PiiPatterns = MappingProxyType({**JAPANESE_PATTERNS, **DEFAULT_PII_PATTERNS})

__all__ = ["JAPANESE_PATTERNS", "PATTERNS"]
