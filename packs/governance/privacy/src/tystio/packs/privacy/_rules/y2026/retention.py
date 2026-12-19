"""Retention and destruction rules for personal information, with the articles that set them."""

from datetime import date

from tystio.packs.privacy._rules import Effect, Effective, Principle, Rule

COVERED_FROM = date(2020, 8, 5)
ALWAYS = Effective()

COUNTING = Principle(
    id="civil_period",
    term="기간의 계산(초일 불산입, 역에 의한 계산, 해당일이 없으면 그 월의 말일)",
    source="민법 제155조, 제157조, 제160조",
    effective=ALWAYS,
)
PURPOSE = Principle(
    id="purpose_achieved",
    term="처리 목적 달성 등으로 불필요하게 된 개인정보의 지체 없는 파기",
    source="개인정보 보호법 제21조제1항 본문",
    effective=ALWAYS,
)
SEPARATION = Principle(
    id="separate_storage",
    term="다른 법령에 따라 보존하는 개인정보의 분리 저장·관리",
    source="개인정보 보호법 제21조제1항 단서, 제21조제3항",
    effective=ALWAYS,
)

RULES = (
    Rule(
        id="ecommerce_advertising",
        term="표시·광고에 관한 기록",
        source="전자상거래법 제6조제1항·제3항, 같은 법 시행령 제6조제1항제1호",
        effective=ALWAYS,
        category="advertising",
        months=6,
        effect=Effect.KEEP,
        counted_from="the day the record was made",
    ),
    Rule(
        id="ecommerce_contract",
        term="계약 또는 청약철회 등에 관한 기록",
        source="전자상거래법 제6조제1항·제3항, 같은 법 시행령 제6조제1항제2호",
        effective=ALWAYS,
        category="contract",
        months=60,
        effect=Effect.KEEP,
        counted_from="the day the record was made",
    ),
    Rule(
        id="ecommerce_payment",
        term="대금결제 및 재화등의 공급에 관한 기록",
        source="전자상거래법 제6조제1항·제3항, 같은 법 시행령 제6조제1항제3호",
        effective=ALWAYS,
        category="payment",
        months=60,
        effect=Effect.KEEP,
        counted_from="the day the record was made",
    ),
    Rule(
        id="ecommerce_complaint",
        term="소비자의 불만 또는 분쟁처리에 관한 기록",
        source="전자상거래법 제6조제1항·제3항, 같은 법 시행령 제6조제1항제4호",
        effective=ALWAYS,
        category="complaint",
        months=36,
        effect=Effect.KEEP,
        counted_from="the day the record was made",
    ),
    Rule(
        id="telecom_record",
        term=(
            "전기통신사업자가 보관하는 통신사실확인자료(법 제2조제11호가목부터 라목까지 및 바목): "
            "12개월 이상"
        ),
        source="통신비밀보호법 제15조의2제2항, 같은 법 시행령 제41조제2항제1호 본문",
        effective=ALWAYS,
        category="telecom_record",
        months=12,
        effect=Effect.KEEP,
        counted_from="the day the record was made",
    ),
    Rule(
        id="local_call_record",
        term="전기통신사업자가 보관하는 시외·시내전화역무 관련 통신사실확인자료: 6개월 이상",
        source="통신비밀보호법 제15조의2제2항, 같은 법 시행령 제41조제2항제1호 단서",
        effective=ALWAYS,
        category="local_call_record",
        months=6,
        effect=Effect.KEEP,
        counted_from="the day the record was made",
    ),
    Rule(
        id="internet_log",
        term=(
            "전기통신사업자가 보관하는 컴퓨터통신·인터넷 로그기록자료와 접속지 추적자료"
            "(법 제2조제11호마목·사목): 3개월 이상"
        ),
        source="통신비밀보호법 제15조의2제2항, 같은 법 시행령 제41조제2항제2호",
        effective=ALWAYS,
        category="internet_log",
        months=3,
        effect=Effect.KEEP,
        counted_from="the day the log was made",
    ),
    Rule(
        id="tax_records",
        term="장부 및 증거서류",
        source="국세기본법 제85조의3제2항",
        effective=ALWAYS,
        category="tax_book",
        months=60,
        effect=Effect.KEEP,
        counted_from="the statutory filing deadline of the tax period; the period runs after it",
    ),
    Rule(
        id="offshore_tax_records",
        term="역외거래에 관한 장부 및 증거서류",
        source="국세기본법 제85조의3제2항(역외거래)",
        effective=ALWAYS,
        category="offshore_tax_book",
        months=84,
        effect=Effect.KEEP,
        counted_from="the statutory filing deadline of the tax period; the period runs after it",
    ),
    Rule(
        id="commercial_books",
        term="상업장부와 영업에 관한 중요서류",
        source="상법 제33조제1항 본문, 제33조제2항",
        effective=ALWAYS,
        category="commercial_book",
        months=120,
        effect=Effect.KEEP,
        counted_from="the day the books were closed",
    ),
    Rule(
        id="commercial_slips",
        term="전표 또는 이와 유사한 서류",
        source="상법 제33조제1항 단서",
        effective=ALWAYS,
        category="commercial_slip",
        months=60,
        effect=Effect.KEEP,
        counted_from="the day the slip was made",
    ),
    Rule(
        id="inactive_account",
        term="1년 동안 이용하지 아니하는 이용자의 개인정보 파기 또는 분리 저장·관리(유효기간제)",
        source=(
            "구 개인정보 보호법(2023. 3. 14. 법률 제19234호로 개정되기 전의 것) 제39조의6, "
            "구 같은 법 시행령 제48조의5"
        ),
        effective=Effective(start=date(2020, 8, 5), end=date(2023, 9, 14)),
        category="service_account",
        months=12,
        effect=Effect.EXPIRE,
        counted_from="the user's last use of the service",
    ),
)
