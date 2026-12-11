"""The Korean terms behind the privacy pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS = MappingProxyType(
    {
        "개인정보의 파기": "destroy",
        "파기 또는 분리 저장·관리": "destroy_or_separate",
        "보존": "retain",
        "보유기간": "retention",
        "처리 목적 달성": "purpose_ended",
        "기산일": "starts",
        "보존 의무 종료일": "until",
        "적용 조문": "applied",
        "근거 조문": "sources",
        "판단 기준일": "on",
        "분리 저장": "separate_storage",
        "표시·광고에 관한 기록": "advertising",
        "계약 또는 청약철회 등에 관한 기록": "contract",
        "대금결제 및 재화등의 공급에 관한 기록": "payment",
        "소비자의 불만 또는 분쟁처리에 관한 기록": "complaint",
        "통신사실확인자료(로그기록자료)": "internet_log",
        "통신사실확인자료(가목부터 라목까지 및 바목)": "telecom_record",
        "시외·시내전화역무 관련 통신사실확인자료": "local_call_record",
        "장부 및 증거서류": "tax_book",
        "역외거래에 관한 장부 및 증거서류": "offshore_tax_book",
        "상업장부": "commercial_book",
        "전표": "commercial_slip",
        "유효기간제(휴면계정)": "service_account",
    }
)
AVOID = MappingProxyType(
    {
        "dormant": "service_account",
        "purge": "destroy",
        "delete": "destroy",
    }
)

__all__ = ["AVOID", "TERMS"]
