"""The Korean terms behind the kr pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "주민등록번호": "resident",
        "사업자등록번호": "business",
        "법인등록번호": "corporate",
        "검증번호": "check",
        "생년월일": "birth",
        "성별 자리": "gender",
        "전화번호": "phone",
        "지역번호": "area",
        "대표번호": "representative",
        "국가번호": "country",
        "국제전화 식별번호": "international",
    }
)
AVOID = MappingProxyType(
    {
        "rrn": "resident",
        "ssn": "resident",
        "jumin": "resident",
        "brn": "business",
        "crn": "corporate",
        "dob": "birth",
        "sex": "gender",
        "tel": "phone",
    }
)

__all__ = ["AVOID", "TERMS"]
