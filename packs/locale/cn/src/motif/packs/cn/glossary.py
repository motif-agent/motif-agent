"""The Chinese terms behind the cn pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "居民身份证号码": "resident",
        "统一社会信用代码": "credit",
        "校验码": "check",
        "出生日期": "birth",
        "电话号码": "phone",
        "手机号码": "mobile",
        "固定电话": "landline",
        "长途区号": "area",
        "国家代码": "country",
        "国际": "international",
        "邮政编码": "postal",
    }
)
AVOID = MappingProxyType(
    {
        "sfz": "resident",
        "shenfenzheng": "resident",
        "uscc": "credit",
        "dob": "birth",
        "tel": "phone",
        "cell": "mobile",
        "fixed": "landline",
        "zip": "postal",
        "postcode": "postal",
    }
)

__all__ = ["AVOID", "TERMS"]
