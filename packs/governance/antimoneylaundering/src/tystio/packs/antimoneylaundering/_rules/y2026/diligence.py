"""Customer due diligence triggers for new accounts and occasional transactions."""

from datetime import date
from decimal import Decimal

from tystio.agent.contracts import Money
from tystio.packs.antimoneylaundering._rules import Effective, Trigger

COVERED_FROM = date(2019, 7, 1)
ALWAYS = Effective()

RULES = (
    Trigger(
        id="account_opening",
        term="계좌의 신규 개설",
        source="특정금융정보법 제5조의2제1항제1호",
        effective=ALWAYS,
        kind="account_opening",
        amount=None,
    ),
    Trigger(
        id="occasional_wire",
        term="일회성 금융거래등: 전신송금, 100만원 이상",
        source="특정금융정보법 제5조의2제1항제1호, 같은 법 시행령 제10조의3제1항",
        effective=ALWAYS,
        kind="wire_transfer",
        amount=Money(Decimal(1000000), "KRW"),
    ),
    Trigger(
        id="occasional_foreign",
        term="일회성 금융거래등: 외국통화로 표시된 외국환거래, 1만 미합중국달러 이상",
        source="특정금융정보법 제5조의2제1항제1호, 같은 법 시행령 제10조의3제1항",
        effective=ALWAYS,
        kind="foreign_exchange",
        amount=Money(Decimal(10000), "USD"),
    ),
    Trigger(
        id="occasional_other",
        term="일회성 금융거래등: 그 밖의 금융거래, 1천만원 이상",
        source="특정금융정보법 제5조의2제1항제1호, 같은 법 시행령 제10조의3제1항",
        effective=ALWAYS,
        kind="other",
        amount=Money(Decimal(10000000), "KRW"),
    ),
)
