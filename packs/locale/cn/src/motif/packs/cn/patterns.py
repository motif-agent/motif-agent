"""Chinese kinds come first so they win ties; 18 characters shaped like a birth date are an ID."""

from types import MappingProxyType

from motif.agent.packkit import DEFAULT_PII_PATTERNS, PiiPatterns

GAP = r"(?:\s{0,3}[-.－]\s{0,3}|\s{0,3})"
COUNTRY = r"(?:\+|00)86"
BIRTH = r"(?:18|19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])"
AREA = r"(?:10|2[0-57-9]|[3-9][0-9]{2})"
CHINESE_PATTERNS: PiiPatterns = MappingProxyType(
    {
        "resident_number": (
            rf"(?<![0-9A-Za-z])[1-9][0-9]{{5}}{BIRTH}[0-9]{{3}}[0-9Xx](?![0-9A-Za-z])",
        ),
        "mobile_phone": (
            rf"(?<![0-9])(?:{COUNTRY}{GAP})?1[3-9][0-9]{GAP}[0-9]{{4}}{GAP}[0-9]{{4}}(?![0-9])",
        ),
        "landline_phone": (
            rf"(?<![0-9])(?:{COUNTRY}{GAP}|[(（]?0){AREA}[)）]?{GAP}[2-9][0-9]{{2,3}}{GAP}[0-9]{{4}}(?![0-9])",
        ),
        "credit_code": (
            r"(?<![0-9A-Za-z])[1-9ANY][1-9][0-9]{6}[0-9A-HJ-NPQRTUWXY]{10}(?![0-9A-Za-z])",
        ),
        "passport_number": (
            r"(?<![A-Za-z0-9])(?:[EG][0-9]{8}|E[A-HJ-NP-Z][0-9]{7})(?![A-Za-z0-9])",
        ),
    }
)
PATTERNS: PiiPatterns = MappingProxyType({**CHINESE_PATTERNS, **DEFAULT_PII_PATTERNS})

__all__ = ["CHINESE_PATTERNS", "PATTERNS"]
