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

모든 팩은 `motif-agent` 배포본 안에 들어 있어 코어 버전이 곧 팩 버전입니다. 쓰는 팩을 코어의
extra로 적으면 그 팩에 필요한 서드파티 패키지가 함께 설치되고, import 경로는 `motif.packs.<팩>`입니다.
extra 없이 설치한 팩은 빠진 패키지가 필요한 순간에 `ImportError`를 냅니다.

| 팩 | 설치 | 추가로 설치되는 것 |
|---|---|---|
| `ko` | `pip install "motif-agent[ko]"` | 없음 |
| `zh` | `pip install "motif-agent[zh]"` | 없음 |
| `en` | `pip install "motif-agent[en]"` | 없음 |
| `kr` | `pip install "motif-agent[kr]"` | 없음 |
| `cn` | `pip install "motif-agent[cn]"` | 없음 |
| `us` | `pip install "motif-agent[us]"` | 없음 |
| `ja` | `pip install "motif-agent[ja]"` | 없음 |
| `jp` | `pip install "motif-agent[jp]"` | 없음 |
| `finance` | `pip install "motif-agent[finance]"` | 없음 |
| `hwpx` | `pip install "motif-agent[hwpx]"` | 없음 |
| `xlsx` | `pip install "motif-agent[xlsx]"` | 없음 |
| `docx` | `pip install "motif-agent[docx]"` | 없음 |
| `pptx` | `pip install "motif-agent[pptx]"` | 없음 |
| `dart` | `pip install "motif-agent[dart]"` | `httpx2` |
| `ecos` | `pip install "motif-agent[ecos]"` | `httpx2` |
| `kosis` | `pip install "motif-agent[kosis]"` | `httpx2` |
| `business` | `pip install "motif-agent[business]"` | `httpx2` |
| `privacy` | `pip install "motif-agent[privacy]"` | 없음 |
| `antimoneylaundering` | `pip install "motif-agent[antimoneylaundering]"` | 없음 |
| `pdf` | `pip install "motif-agent[pdf]"` | `pypdf[crypto]` |
| `iso20022` | `pip install "motif-agent[iso20022]"` | 없음 |

여러 팩은 `motif-agent[ko,kr,finance]`처럼 함께 고르고, `motif-agent[all]`은 모든 팩의 의존성을 설치합니다.
`motif-agent pack list --load`는 모든 팩을 보여 주고, 아직 extra가 필요한 팩은 그 extra를 알려 줍니다.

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
`星期五`, 영어의 `3/5`)은 `None`을 돌려주고, `date.resolve`는 모델이 있으면 모델에 묻습니다. 한국어는
월을 먼저 쓰므로 `ko.date.resolve`는 `3/5`만 있으면 올해 3월 5일로 읽습니다.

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

## 국가: `cn`

```python
from motif.packs.cn import identifier, phone

identifier.validate("11010119900307125x", "resident").value  # "11010119900307125X"
identifier.mask("110101199003071233", "resident")            # "**************1233"
identifier.detect("代码 91110108MA01ABCDEN")                  # 찾은 신분증 번호·신용 코드와 각각의 검사 결과
phone.format("+86 138-1234-5678")                             # "138 1234 5678"
phone.format("010-62345678", international=True)             # "+86 10 6234 5678"
```

주민 신분증 번호(GB 11643)와 통일사회신용코드(GB 32100)는 검증 문자로 확인합니다. `cn.profile`은
신분증·전화·신용 코드·여권 번호를 가립니다.

## 국가: `us`

```python
from motif.packs.us import identifier, phone, routing

identifier.validate("123456789", "social").value     # "123-45-6789"
identifier.validate("666-12-3456", "social").reason  # "area 666 is never issued"
identifier.mask("123-45-6789", "social")             # "***-**-6789"
phone.format("+1 202.555.0123")                      # "(202) 555-0123"
routing.validate("123456780").valid                  # True
```

사회보장번호(SSN), ITIN, EIN은 발급하지 않는 범위를, 은행 routing 번호는 3-7-1 검증 숫자를,
전화번호는 NANP 규칙을 확인합니다. `us.profile`은 하이픈으로 쓴 SSN·ITIN·EIN과 NANP 전화번호를 가립니다.
## 일본어: `ja`, `jp`

```python
from datetime import date
from motif.packs import ja, jp
from motif.packs.ja import number, period, quantity
from motif.packs.jp import identifier, phone, postal

number.parse("1億2000万").value                 # Decimal("120000000")
number.parse("約3万").exact                     # False
period.parse("1年半").iso                       # "P1Y6M"
quantity.parse("30平米").unit                   # "m2"
ja.date.resolve("令和6年4月1日", date(2026, 12, 10)).isoformat()  # "2024-04-01"
identifier.validate("7000012050002", "corporate").valid      # True
phone.format("+81 90 1234 5678")                # "090-1234-5678"
postal.validate("〒1008994").value              # "100-8994"
await normalize.normalize(ctx, text, steps=ja.text.STEPS)  # ウ゛는 ウ와 공백이 아니라 ヴ
await pii.mask(ctx, text, patterns=jp.patterns.PATTERNS)
```

`ja`는 한자·大字 수사, 明治(그레고리력을 쓴 1873년부터)부터 令和까지의 연호와 元年, `R6.4.1`을
읽습니다. `キロ`만 쓴 단위와 `来週日曜日`은 두 가지로 읽히므로 답하지 않습니다. `jp`는 個人番号와
法人番号를 검사 숫자로 확인하고 전화번호를 E.164로 줍니다. 03, 06 밖의 유선 번호는 지역번호를
띄어 쓴 경우에만 하이픈 형식으로 바꿉니다.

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

본문의 문단과 표만 읽습니다. 변경 추적으로 삭제 표시된 텍스트는 빼고, `text.extract`도 `table.extract`처럼
병합된 셀이 덮은 열을 빈 칸으로 둡니다. `document.parse`는 어느 파서로 읽든 원본을 4 MiB까지 받고, 한
페이지에 100,000자까지 최대 100페이지를 돌려줍니다. 구역마다 새 페이지에서 시작하고, 더 긴 구역은 들어가는
곳의 줄 끝에서 잘라 다음 페이지로 이어집니다. 100페이지를 넘어야 하는 문서는 거부합니다.

## 포맷: `pdf`

```python
from motif.agent.blocks import document
from motif.agent.sdk import Runtime
from motif.packs.pdf import PdfParser, form, metadata, outline, text

text.extract(data, first=2, last=3)      # 페이지마다 PageText(number, text), layout=True는 단 배치 유지
metadata.extract(data)                   # 제목, 저자, datetime 날짜, 페이지 수, 암호화 여부
form.extract(data)                       # AcroForm 필드마다 FormField(name, kind, value)
outline.extract(data)                    # 읽는 순서대로 Bookmark(title, level, page)
text.extract(locked, password="secret")  # 암호화된 PDF는 암호 없이 거부

parser = PdfParser()
runtime = Runtime.development(providers=[parser])
async with runtime.run("read") as ctx:
    parsed = await document.parse(ctx, data, provider=parser, media_type="application/pdf")
```

pypdf(BSD, 순수 파이썬)로 PDF를 읽습니다. 외부 자원을 가져오거나 JavaScript를 실행하거나 외부
디코더를 부르지 않습니다. PDF 페이지 하나가 `document.parse`의 한 페이지이고,
`PdfParser(password=..., executor=...)`는 암호화된 PDF를 열고 프로세스 풀에서 실행할 수 있습니다.
팩의 함수와 도구는 PDF를 32 MiB와 2,000페이지, 풀어낸 스트림 하나는 8 MiB, 한 번 호출에서 풀어낸
내용은 64 MiB, 페이지 하나의 텍스트는 100,000자, 호출 하나의 텍스트는 1,000,000자까지 읽습니다.
`document.parse`에서는 원본이 4 MiB까지이고 `PdfParser`는 100페이지까지 읽습니다. 손상되었거나 한도를
넘는 PDF는 `ValueError`입니다. 도구는 암호화된 PDF를 거부하므로 암호가 도구 인자에 들어가지 않습니다.
## 프로토콜: `iso20022`

```python
from motif.packs.iso20022 import TotalsVerifier, amount, totals
from motif.packs.iso20022.identifier import bic, iban, lei
from motif.packs.iso20022.message import initiation, kind, statement, status, transfer

iban.validate("GB82 WEST 1234 5698 7654 32")  # 유효; 값은 "GB82WEST12345698765432"
bic.validate("COBADEFFXXX").valid              # 유효: 8자 또는 11자
lei.validate("529900T8BM49AURSDO55").valid     # 유효: 검증 숫자가 맞음
amount.validate("1.5", "JPY").reason           # 사유: "JPY has 0 decimal places"

kind.parse(data)                  # 네임스페이스에서 읽은 종류와 버전
message = initiation.parse(data)  # 그룹 헤더, 지급 묶음, 이체
totals.reconcile(message)         # NbOfTxs와 CtrlSum이 맞으면 빈 튜플
initiation.encode(message)        # pain.001 XML 바이트(03, 09 버전)
transfer.parse(data)              # pacs.008 은행 간 이체
statement.parse(data)             # camt.053 잔액과 거래, CRDT 또는 DBIT
status.parse(data)                # pain.002 그룹·지급·거래별 상태
verifier = TotalsVerifier("payment.totals")  # 내보낸 XML의 합계를 다시 계산
```

pain.001(03, 08–11), pacs.008(02, 08–10), camt.053(02, 04, 06, 08, 10), pain.002(03, 10, 11)를
읽고, 다른 네임스페이스는 거부합니다. XML은 DOCTYPE과 엔티티 없이 16 MiB, 요소 500,000개, 깊이 32단까지
읽습니다. 금액은 `Decimal` 금액의 `Money`, 날짜는 `date`나 `datetime`입니다. `CtrlSum`은 스키마의
DecimalNumber(최대 18자리, 소수점 아래 17자리)로 읽습니다. 쓰기는 합계가 맞지 않거나, XML 1.0이 허용하지
않는 문자가 텍스트에 있거나, IBAN, BIC, LEI, 금액이 검증을 통과하지 못하거나, 03 버전에서 BIC가 그 버전의
옛 형식(예: `DEUTDE01`은 안 됨)에 맞지 않으면 거부합니다.
## 포맷: `xlsx`, `docx`, `pptx`

```python
from motif.packs import docx, pptx, xlsx

xlsx.sheet.extract(data)                 # 셀 값의 타입을 지킨 시트: str, Decimal, bool, date, ...
xlsx.sheet.extract(data, formulas=True)  # 수식의 텍스트까지
xlsx.table.extract(data)                 # 시트마다 값의 행으로
docx.body.extract(data)                  # 스타일·제목 수준·목록 수준을 가진 문단과 표
docx.text.extract(data)                  # 문단이나 표의 행마다 한 줄
pptx.slide.extract(data, notes=True)     # 슬라이드마다 제목, 텍스트 틀, 표, 그리고 발표자 노트
pptx.table.extract(data)                 # 표를 셀 문자열의 행으로

parser = pptx.PptxParser(notes=True)  # xlsx.XlsxParser(), docx.DocxParser()도 같음
```

스프레드시트의 수는 `float`가 아니라 `Decimal`입니다. 날짜 서식으로 보이는 수는 통합 문서의 1900·1904
날짜 체계에 따라 `date`, `datetime`, `time`이 되고, 수식은 함께 저장된 값을 돌려주며, 병합된 범위의
값은 왼쪽 위 셀에 둡니다. `document.parse`에서 시트와 구역은 `hwpx`처럼 새 페이지에서 시작해 100,000자를
넘으면 다음 페이지로 이어지고, 슬라이드는 한 페이지입니다. `hwpx`와 같이 문서의 본문만 읽고
머리글·바닥글·각주·댓글·글상자는 읽지 않으며, 매크로는 실행하지 않습니다. 발표자 노트는 `notes=True`일
때만 읽고, `pptx` 도구는 늘 이 값을 씁니다. `hwpx`, `xlsx`, `docx`, `pptx` 네 팩은 32 MiB까지의 파일을
압축 항목 4,096개, 부분 하나 16 MiB, 풀어낸 전체 64 MiB, XML 요소 500,000개와 속성 1,000,000개까지
DOCTYPE과 엔티티 선언 없이 읽습니다.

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

## 연동: `ecos`

```python
from motif.packs import ecos

app.provider(ecos.PROVIDER, origins=[ecos.ORIGIN], kind="service", transport=ecos.KeyTransport())
app.include(ecos.pack)

@app.agent
async def base_rate(ctx):
    page = await ecos.series.fetch(ctx, "722Y001", "M", start="202301", end="202312", items=["0101000"])
    tables = await ecos.table.fetch(ctx, code="722Y001")
    return [(found.time, found.value) for found in page.observations]
```

ECOS는 한국은행 경제통계시스템입니다. 키는 `KeyTransport(key)`나 환경 변수 `ECOS_API_KEY`에서 가져옵니다.
ECOS는 키를 경로에 받는데, 다른 키와 같이 transport가 감사 뒤에 붙입니다. `series.fetch`는 `StatisticSearch`,
`indicator.fetch`는 `KeyStatisticList`, `table.fetch`는 `StatisticTableList`, `item.fetch`는
`StatisticItemList`를 읽습니다. 값은 `Decimal`이고 빈 값은 `None`입니다.

## 연동: `kosis`

```python
from motif.packs import kosis

app.provider(kosis.PROVIDER, origins=[kosis.ORIGIN], kind="service", transport=kosis.KeyTransport())
app.include(kosis.pack)

@app.agent
async def population(ctx):
    tables = await kosis.table.fetch(ctx, "주민등록인구")
    rows = await kosis.data.fetch(ctx, "101", "DT_1B040A3", "Y", items=["T20"], levels=[["ALL"]], latest=1)
    return [(row.classifications[0].name, row.value) for row in rows]
```

키는 `KeyTransport(key)`나 환경 변수 `KOSIS_API_KEY`에서 가져옵니다. `data.fetch`는 표 하나의
`statisticsParameterData.do`를 `start`·`end`나 최근 시점 수 `latest`로 읽고, `table.fetch`는 낱말로 표를
찾습니다. 셀이 숫자가 아니면 `value`는 `None`이고 `text`에 KOSIS가 보낸 값이 남습니다.

## 연동: `business`

```python
from motif.packs import business

app.provider(business.PROVIDER, origins=[business.ORIGIN], kind="service", transport=business.KeyTransport())
app.include(business.pack)

@app.agent
async def check(ctx):
    states = await business.status.fetch(ctx, ["123-45-67891"])
    claimed = business.authenticity.Registration("123-45-67891", "20200102", "홍길동")
    verdicts = await business.authenticity.fetch(ctx, [claimed])
    return [(found.number, found.state) for found in states]
```

공공데이터포털(data.go.kr)의 국세청 사업자등록 상태조회와 진위확인입니다. 디코딩된 서비스 키는
`KeyTransport(key)`나 환경 변수 `DATA_GO_KR_SERVICE_KEY`에서 가져옵니다. 번호마다 검증 숫자를 호출 전에
확인하고(`business.number.validate`), 한 번에 100개까지 보냅니다.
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
currency.evaluate(deposits).totals[0].due.isoformat()  # "2026-12-31"
dollars = {**cash, "amount": {"amount": "20000", "currency": "USD"}}
currency.evaluate([dollars]).excluded[0].reason  # "foreign_currency_cash"
wire = {"amount": "1000000", "currency": "KRW"}
diligence.evaluate("wire_transfer", "2026-12-10", amount=wire).required  # True
suspicious.evaluate({"illegal_property": "funds traced to fraud"}, "2026-12-10").deadline  # "without_delay"
```

두 팩은 판단을 돕는 도구이며 법률 자문이 아닙니다. 판정에 따라 행동하기 전에 시행 중인 법령과 대조해
확인하세요. 판정마다 적용한 규칙 id와 근거 조문을 담고, 주어진 날짜에 시행 중인 규칙만 씁니다. 구
개인정보 보호법의 1년 미이용자 조치(유효기간제)는 2020-08-05부터 2023-09-14까지만 적용하고, 파기 대신
분리 저장·관리도 허용했으므로 `"destroy_or_separate"`로 판정합니다. 기간은 기산일 다음 날부터 셉니다(민법
제157조, 제160조). 장부 및 증거서류는 5년, 역외거래는 7년 보존합니다(`offshore_tax_book`).
통신사실확인자료 보관기간(12개월, 시외·시내전화는 6개월, 인터넷 로그기록은 3개월)은 최소 기간이며
전기통신사업자에게만 적용됩니다.

현금은 고객별·거래일별로 지급과 영수를 따로 합산합니다. 고객 키는 실명번호에서 만든 식별자여야 하며,
유니코드 NFKC로 정규화하고 공백을 하나로 줄여 읽으므로 `"A "`와 `"A"`는 같은 고객입니다. 외국통화 현금은
합산하지 않고 `excluded`에 담습니다. 원화로 환산하지 말고 그 통화 그대로 넘기세요. 보고 대상 합계의
보고 기한(`due`)은 거래일부터 30일(거래일 불산입)이며, 토요일·공휴일이어도 미루지 않으므로 법정 기한보다
늦지 않습니다. 의심거래보고는 기준금액이 없어 호출자가 보고 사유를 적습니다. `RetentionVerifier`와
`CurrencyVerifier`는 공개된 판정을 다시 계산해 검증합니다.
