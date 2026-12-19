"""The currency transaction report threshold and deadline, with the articles that set them."""

from datetime import date
from decimal import Decimal

from tystio.agent.contracts import Money
from tystio.packs.antimoneylaundering._rules import Effective, Exclusion, Threshold

COVERED_FROM = date(2019, 7, 1)

RULES = (
    Threshold(
        id="cash_threshold",
        term=(
            "고액 현금거래 보고: 동일인 명의 1거래일 동안 지급한 현금과 영수한 현금을 "
            "각각 합산하여 1천만원 이상이면 30일 이내에 보고"
        ),
        source="특정금융정보법 제4조의2제1항, 같은 법 시행령 제8조의2",
        effective=Effective(start=date(2019, 7, 1)),
        amount=Money(Decimal(10000000), "KRW"),
        days=30,
    ),
)
FOREIGN_CURRENCY = Exclusion(
    id="foreign_currency_cash",
    term="현금(외국통화는 제외한다)",
    source="특정금융정보법 제4조의2제1항",
    effective=Effective(start=date(2019, 7, 1)),
)
