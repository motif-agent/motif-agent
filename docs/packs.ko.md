# Pack

Pack은 표준 블록에 언어·국가·도메인·포맷·연동 지식을 더합니다. 앱은 `include`한 Pack만 쓰고,
표준 블록은 Pack의 규칙을 인자로 받거나 런타임 Profile에서 받습니다.

```python
from motif.agent import App, Profile
from motif.packs import ko, kr

app = App.development(profile=Profile.merge(ko.profile, kr.profile))
app.include(ko.pack)  # tools ko.number.parse, ko.period.parse, ...
```

우선순위는 항상 호출 인자, Profile, 블록 기본값 순입니다.

## 설치

팩은 각각 별도 배포본이고, 코어와 같은 버전으로 함께 릴리스됩니다. 코어의 extra로 고르며,
import 경로는 `motif.packs.<팩>` 그대로입니다.

| 팩 | 설치 | 배포본 |
|---|---|---|
| `ko` | `pip install "motif-agent[ko]"` | `motif-pack-ko` |
| `zh` | `pip install "motif-agent[zh]"` | `motif-pack-zh` |
| `en` | `pip install "motif-agent[en]"` | `motif-pack-en` |
| `kr` | `pip install "motif-agent[kr]"` | `motif-pack-kr` |
| `finance` | `pip install "motif-agent[finance]"` | `motif-pack-finance` |
| `hwpx` | `pip install "motif-agent[hwpx]"` | `motif-pack-hwpx` |
| `dart` | `pip install "motif-agent[dart]"` | `motif-pack-dart` |
| `privacy` | `pip install "motif-agent[privacy]"` | `motif-pack-privacy` |
| `antimoneylaundering` | `pip install "motif-agent[antimoneylaundering]"` | `motif-pack-antimoneylaundering` |

여러 팩은 `motif-agent[ko,kr,finance]`처럼 함께 고르고, `motif-agent[all]`은 모든 팩을 설치합니다.
`motif-agent pack list`로 설치된 팩을 확인합니다.

## 언어: `ko`, `zh`, `en`

```python
from motif.packs.ko import number, period, quantity, hangul

number.parse("삼억 오천만").value        # Decimal("350000000")
number.extract("1,500만 이상, 이천 명")   # 15000000과 2000, 위치 포함
period.parse("1년 2개월").iso            # "P1Y2M"
quantity.parse("2.5킬로").unit           # "kg" (UCUM)
hangul.decompose("한글", initials=True)  # "ㅎㄱ"
```

`zh`, `en`도 같은 함수를 줍니다: `zh.number.parse("三亿五千万")`,
`en.number.parse("three hundred fifty million")`. 모두 공통 계약 `ParsedNumber`, `ParsedPeriod`,
`ParsedQuantity`를 돌려줍니다.

표준 블록의 날짜와 텍스트 정리:

```python
from motif.agent.blocks import date, normalize

await date.resolve(ctx, "다음 주 금요일", today=today, rules=ko.date.resolve)
await date.resolve(ctx, "in two weeks", today=today, rules=en.date.resolve)
await date.resolve(ctx, "下周五", today=today, rules=zh.date.resolve)
await normalize.normalize(ctx, text, steps=ko.text.STEPS)  # ㅋㅋ, ㄱ을 그대로 둠
```

날짜 규칙은 표현 전체가 날짜 하나일 때만 읽습니다. 범위, 기한, 사람마다 다르게 읽는 표현(`next Friday`,
`3/5`, `星期五`)은 `None`을 돌려주고, `date.resolve`는 모델이 있으면 모델에 묻습니다.

## 국가: `kr`

```python
from motif.agent.blocks import pii
from motif.packs.kr import identifier, phone, patterns

identifier.validate("124-81-00998", "business")  # Validation(valid=True, ...)
identifier.detect("주민 900101-1234567")         # 찾은 번호와 각각의 검사 결과
phone.normalize("+82 10 1234 5678")              # "010-1234-5678"
await pii.mask(ctx, text, patterns=patterns.PATTERNS)
```

형식만 확인합니다. 통과한 번호가 실제로 발급된 번호라는 뜻은 아닙니다.

## 도메인: `finance`

```python
from decimal import Decimal
from motif.packs.finance.loan import interest, repayment, schedule
from motif.packs.finance.valuation import irr, npv

repayment.calculate(Decimal("100000000"), Decimal("0.05"), 12, places=0).payment  # 8560748
schedule.generate(Decimal("100000000"), Decimal("0.05"), 12, method="principal")
interest.calculate(Decimal("10000000"), Decimal("0.05"), "2026-01-01", "2026-07-01")
npv.calculate(Decimal("0.1"), [-1000, 500, 400, 300])  # Decimal("10.52")
irr.calculate([-1000, 300, 400, 500])                  # Decimal("0.08896339")
```

금리는 소수(0.05는 5%)입니다. 금액은 `places` 자리에서 반올림하고(기본 2, 원화는 0), 상환표의 마지막
회차가 잔액을 0으로 맞춥니다. `RepaymentVerifier`와 `InterestVerifier`는 공개된 수치를 다시 계산해
검증합니다.

## 포맷: `hwpx`

```python
from motif.agent.blocks import document
from motif.agent.sdk import Runtime
from motif.packs.hwpx import HwpxParser, table, text

text.extract(data)   # 문단이나 표의 행마다 한 줄
table.extract(data)  # 표를 셀 문자열의 행으로

parser = HwpxParser()
runtime = Runtime.development(providers=[parser])
async with runtime.run("read") as ctx:
    parsed = await document.parse(ctx, data, provider=parser, media_type="application/hwp+zip")
```

구역 하나가 한 페이지입니다. 본문의 문단과 표만 읽습니다.

## 연동: `dart`

```python
from motif.packs import dart

app.provider(dart.PROVIDER, origins=[dart.ORIGIN], kind="service", transport=dart.KeyTransport())
app.include(dart.pack)

@app.agent
async def recent(ctx):
    page = await dart.filing.fetch(ctx, "00126380", "20240101", "20240331", kind="A")
    accounts = await dart.statement.fetch(ctx, "00126380", 2023, "11011", division="CFS")
    return [filing.report_name for filing in page.filings]
```

키는 `KeyTransport(key)`나 환경 변수 `DART_API_KEY`에서 가져옵니다. 요청은 `http.client(ctx, "dart")`를 거쳐 외부 서비스 호출로 기록되고,
권한 검사와 감사를 받고, 키는 그 뒤에 붙으므로 감사 기록에 남지 않습니다. 앱은 넘겨받은 transport를
닫지 않으니 `aclose()`를 직접 호출하세요.

## 거버넌스: `privacy`, `antimoneylaundering`

```python
from motif.packs.antimoneylaundering import currency, diligence, suspicious
from motif.packs.privacy import retention

kept = retention.evaluate({"contract": "2021-03-15"}, "2026-12-10", purpose_ended="2021-03-20")
kept.obligation          # "destroy"
kept.until.isoformat()   # "2026-03-15"
kept.applied             # ("ecommerce_contract", "civil_period", "purpose_achieved")

cash = {"customer": "A", "day": "2026-12-01", "direction": "received"}
deposits = [
    {**cash, "amount": {"amount": "6000000", "currency": "KRW"}},
    {**cash, "amount": {"amount": "4000000", "currency": "KRW"}},
]
currency.evaluate(deposits).report  # True
currency.evaluate(deposits).totals[0].amount.amount  # Decimal("10000000")
wire = {"amount": "1000000", "currency": "KRW"}
diligence.evaluate("wire_transfer", "2026-12-10", amount=wire).required  # True
suspicious.evaluate({"illegal_property": "funds traced to fraud"}, "2026-12-10").deadline  # "without_delay"
```

판정마다 적용한 규칙 id와 근거 조문을 담고, 주어진 날짜에 시행 중인 규칙만 씁니다. 1년 미이용자 파기
(유효기간제)는 2020-08-05부터 2023-09-14까지만 적용합니다. 기간은 기산일 다음 날부터 셉니다(민법
제157조, 제160조). 현금은 고객별·거래일별로 지급과 영수를 따로 합산하고, 의심거래보고는 기준금액이
없어 호출자가 보고 사유를 적습니다. `RetentionVerifier`와 `CurrencyVerifier`는 공개된 판정을 다시
계산해 검증합니다.
