"""The grounds for a suspicious transaction report; none of them has an amount threshold."""

from datetime import date

from tystio.packs.antimoneylaundering._rules import Deadline, Effective, Ground

COVERED_FROM = date(2019, 7, 1)
ALWAYS = Effective()

RULES = (
    Ground(
        id="illegal_property",
        term="금융거래등과 관련하여 수수한 재산이 불법재산이라고 의심되는 합당한 근거",
        source="특정금융정보법 제4조제1항제1호",
        effective=ALWAYS,
        deadline=Deadline.WITHOUT_DELAY,
    ),
    Ground(
        id="laundering_suspected",
        term=(
            "금융거래등의 상대방이 자금세탁행위나 공중협박자금조달행위를 하고 있다고 "
            "의심되는 합당한 근거"
        ),
        source="특정금융정보법 제4조제1항제2호",
        effective=ALWAYS,
        deadline=Deadline.WITHOUT_DELAY,
    ),
    Ground(
        id="investigator_report",
        term="금융회사등의 종사자가 범죄수익은닉규제법 등에 따라 관할 수사기관에 신고한 경우",
        source="특정금융정보법 제4조제1항제3호",
        effective=ALWAYS,
        deadline=Deadline.WITHOUT_DELAY,
    ),
)
