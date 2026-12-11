"""Korean kinds come first so they win ties; unseparated runs from 880 (GS1 Korea) are not RRNs."""

from types import MappingProxyType

from motif.agent.packkit import DEFAULT_PII_PATTERNS, PiiPatterns
from motif.packs.kr import phone

GAP = r"(?:\s{0,3}[-.－]\s{0,3}|\s{0,3})"
SPLIT = r"(?:\s{0,3}[-.－]\s{0,3}|\s{1,3})"
LANDLINE_CODES = "|".join(
    code[1:] for code in sorted(phone.PREFIXES, key=len, reverse=True) if code[:2] != "01"
)
BIRTH = r"[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])"
KOREAN_PATTERNS: PiiPatterns = MappingProxyType(
    {
        "mobile_phone": (
            rf"(?<![0-9])(?:\+82{GAP}1[016789]|01[016789]){GAP}[0-9]{{3,4}}{GAP}[0-9]{{4}}(?![0-9])",
        ),
        "resident_number": (
            rf"(?<![0-9])(?:{BIRTH}(?:\s{{0,3}}[-－]\s{{0,3}}|\s)|(?!880){BIRTH})"
            r"[1-8][0-9]{6}(?![0-9])",
        ),
        "landline_phone": (
            rf"(?<![0-9])(?:\+82{GAP}|0)(?:{LANDLINE_CODES}){GAP}[0-9]{{3,4}}{GAP}[0-9]{{4}}(?![0-9])",
            rf"(?<![0-9])1[568][0-9]{{2}}{SPLIT}[0-9]{{4}}(?![0-9])",
        ),
        "business_number": (r"(?<![0-9-－])[0-9]{3}[-－][0-9]{2}[-－][0-9]{5}(?![0-9-－])",),
        "corporate_number": (r"(?<![0-9-－])[0-9]{6}[-－][0-9]{7}(?![0-9-－])",),
        "passport_number": (
            r"(?<![A-Za-z0-9])[MSRGD](?:[0-9]{8}|[0-9]{3}[A-Z][0-9]{4})(?![A-Za-z0-9])",
        ),
        "driver_license": (
            r"(?<![0-9-－])(?:1[1-9]|2[0-8])[-－][0-9]{2}[-－][0-9]{6}[-－][0-9]{2}(?![0-9-－])",
        ),
    }
)
PATTERNS: PiiPatterns = MappingProxyType({**KOREAN_PATTERNS, **DEFAULT_PII_PATTERNS})

__all__ = ["KOREAN_PATTERNS", "PATTERNS"]
