"""The Korean terms behind the anti-money laundering pack's names, and the words they avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "고액 현금거래 보고": "currency",
        "의심되는 거래의 보고": "suspicious",
        "고객확인": "diligence",
        "현금": "cash",
        "지급": "paid",
        "영수": "received",
        "동일인(명의인)": "customer",
        "거래일": "day",
        "보고 대상": "report",
        "기준금액": "threshold",
        "합산 금액": "total",
        "보고 기한(30일 이내)": "due",
        "외국통화(현금에서 제외)": "excluded",
        "보고 사유": "grounds",
        "지체 없이": "without_delay",
        "계좌의 신규 개설": "account_opening",
        "전신송금": "wire_transfer",
        "외국환거래": "foreign_exchange",
        "일회성 금융거래": "other",
        "불법재산": "illegal_property",
        "자금세탁행위": "laundering_suspected",
        "수사기관 신고": "investigator_report",
    }
)
AVOID = MappingProxyType(
    {
        "ctr": "currency",
        "cdd": "diligence",
        "kyc": "diligence",
    }
)

__all__ = ["AVOID", "TERMS"]
