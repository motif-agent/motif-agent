"""The Japanese terms behind the jp pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "個人番号": "individual",
        "マイナンバー": "individual",
        "法人番号": "corporate",
        "検査用数字": "check",
        "電話番号": "phone",
        "携帯電話": "mobile",
        "固定電話": "landline",
        "IP電話": "internet",
        "着信課金": "freephone",
        "統一番号": "unified",
        "市外局番": "area",
        "加入者番号": "subscriber",
        "国番号": "country",
        "郵便番号": "postal",
        "郵便マーク": "marks",
    }
)
AVOID = MappingProxyType(
    {
        "mynumber": "individual",
        "kojin": "individual",
        "houjin": "corporate",
        "tel": "phone",
        "keitai": "mobile",
        "zip": "postal",
        "yubin": "postal",
    }
)

__all__ = ["AVOID", "TERMS"]
