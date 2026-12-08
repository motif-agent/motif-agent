"""The Korean terms behind the finance pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "원금": "principal",
        "이자": "interest",
        "연이율": "annual_rate",
        "할인율": "rate",
        "상환": "repayment",
        "상환표": "schedule",
        "상환 방식": "method",
        "원리금균등상환": "annuity",
        "원금균등상환": "principal",
        "만기일시상환": "bullet",
        "상환 개월 수": "months",
        "월 상환액": "payment",
        "잔액": "balance",
        "일수 계산 관례": "convention",
        "소수 자릿수": "places",
        "현금흐름": "flows",
        "순현재가치": "npv",
        "내부수익률": "irr",
    }
)
AVOID = MappingProxyType(
    {
        "apr": "annual_rate",
        "pmt": "payment",
        "bal": "balance",
        "cf": "flows",
        "cashflow": "flows",
        "nper": "months",
    }
)

__all__ = ["AVOID", "TERMS"]
