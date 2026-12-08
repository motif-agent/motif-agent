"""Korean kinds come first so they win ties; unseparated runs from 880 (GS1 Korea) are not RRNs."""

from types import MappingProxyType

from motif.agent.blocks.pii import DEFAULT_PATTERNS, Patterns
from motif.packs.kr import phone

GAP = r"(?:\s{0,3}[-.]\s{0,3}|\s{0,3})"
SPLIT = r"(?:\s{0,3}[-.]\s{0,3}|\s{1,3})"
LANDLINE_CODES = "|".join(
    code[1:] for code in sorted(phone.PREFIXES, key=len, reverse=True) if code[:2] != "01"
)
BIRTH = r"\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
KOREAN_PATTERNS: Patterns = MappingProxyType(
    {
        "mobile_phone": (
            rf"(?<!\d)(?:\+82{GAP}1[016789]|01[016789]){GAP}\d{{3,4}}{GAP}\d{{4}}(?!\d)",
        ),
        "resident_number": (rf"(?<!\d)(?:{BIRTH}[-\s]|(?!880){BIRTH})[1-8]\d{{6}}(?!\d)",),
        "landline_phone": (
            rf"(?<!\d)(?:\+82{GAP}|0)(?:{LANDLINE_CODES}){GAP}\d{{3,4}}{GAP}\d{{4}}(?!\d)",
            rf"(?<!\d)1[568]\d{{2}}{SPLIT}\d{{4}}(?!\d)",
        ),
        "business_number": (r"(?<![\d-])\d{3}-\d{2}-\d{5}(?![\d-])",),
        "corporate_number": (r"(?<![\d-])\d{6}-\d{7}(?![\d-])",),
        "passport_number": (r"(?<![A-Za-z0-9])[MSRGD](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Za-z0-9])",),
        "driver_license": (r"(?<![\d-])(?:1[1-9]|2[0-8])-\d{2}-\d{6}-\d{2}(?![\d-])",),
    }
)
PATTERNS: Patterns = MappingProxyType({**KOREAN_PATTERNS, **DEFAULT_PATTERNS})

__all__ = ["KOREAN_PATTERNS", "PATTERNS"]
