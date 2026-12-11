# Packs

Packs add language, locale, domain, format and integration knowledge to the standard blocks.
An app uses a pack only when it includes it, and standard blocks take a pack's rules as
arguments or from a runtime profile.

```python
from motif.agent import App, Profile
from motif.packs import ko, kr

app = App.development(profile=Profile.merge(ko.profile, kr.profile))
app.include(ko.pack)  # tools ko.number.parse, ko.period.parse, ...
```

The order is always: the caller's argument, then the profile, then the block's default.

## Install

Every pack ships inside the `motif-agent` distribution, so the core version is the pack version.
Name a pack as an extra of the core to install the third-party packages it needs; the import path
is `motif.packs.<pack>`. Without its extra, such a pack raises `ImportError` when it reaches
for the missing package.

| Pack | Install | Adds |
|---|---|---|
| `ko` | `pip install "motif-agent[ko]"` | nothing |
| `zh` | `pip install "motif-agent[zh]"` | nothing |
| `en` | `pip install "motif-agent[en]"` | nothing |
| `kr` | `pip install "motif-agent[kr]"` | nothing |
| `cn` | `pip install "motif-agent[cn]"` | nothing |
| `us` | `pip install "motif-agent[us]"` | nothing |
| `ja` | `pip install "motif-agent[ja]"` | nothing |
| `jp` | `pip install "motif-agent[jp]"` | nothing |
| `finance` | `pip install "motif-agent[finance]"` | nothing |
| `hwpx` | `pip install "motif-agent[hwpx]"` | nothing |
| `xlsx` | `pip install "motif-agent[xlsx]"` | nothing |
| `docx` | `pip install "motif-agent[docx]"` | nothing |
| `pptx` | `pip install "motif-agent[pptx]"` | nothing |
| `dart` | `pip install "motif-agent[dart]"` | `httpx2` |
| `ecos` | `pip install "motif-agent[ecos]"` | `httpx2` |
| `kosis` | `pip install "motif-agent[kosis]"` | `httpx2` |
| `business` | `pip install "motif-agent[business]"` | `httpx2` |
| `privacy` | `pip install "motif-agent[privacy]"` | nothing |
| `antimoneylaundering` | `pip install "motif-agent[antimoneylaundering]"` | nothing |
| `pdf` | `pip install "motif-agent[pdf]"` | `pypdf[crypto]` |
| `iso20022` | `pip install "motif-agent[iso20022]"` | nothing |

Combine them (`motif-agent[ko,kr,finance]`) or take the dependencies of every pack with
`motif-agent[all]`. `motif-agent pack list --load` shows every pack and names the extra a pack still needs.

## Languages: `ko`, `zh`, `en`

```python
from motif.packs.ko import number, period, quantity, hangul

number.parse("삼억 오천만").value        # Decimal("350000000")
number.extract("1,500만 이상, 이천 명")   # 15000000 and 2000, with positions
period.parse("1년 2개월").iso            # "P1Y2M"
quantity.parse("2.5킬로").unit           # "kg" (UCUM)
hangul.decompose("한글", initials=True)  # "ㅎㄱ"
```

`zh` and `en` give the same functions: `zh.number.parse("三亿五千万")`,
`en.number.parse("three hundred fifty million")`. All return the shared contracts
`ParsedNumber`, `ParsedPeriod` and `ParsedQuantity`.

Dates and text for standard blocks:

```python
from motif.agent.blocks import date, normalize

await date.resolve(ctx, "다음 주 금요일", today=today, rules=ko.date.resolve)
await date.resolve(ctx, "in two weeks", today=today, rules=en.date.resolve)
await date.resolve(ctx, "下周五", today=today, rules=zh.date.resolve)
await normalize.normalize(ctx, text, steps=ko.text.STEPS)  # keeps ㅋㅋ, ㄱ
```

Date rules read one whole date. A range, a deadline, or a form people read differently
(`next Friday`, `星期五`, or `3/5` in English) gives `None`, and `date.resolve` asks the model if
one is given. Korean writes the month first, so `ko.date.resolve` reads a lone `3/5` as 5 March
of this year.

## Locale: `kr`

```python
from motif.agent.blocks import pii
from motif.packs.kr import identifier, phone, patterns

identifier.validate("124-81-00998", "business")  # Validation(valid=True, ...)
identifier.detect("주민 900101-1234567")         # found numbers with their checks
phone.normalize("+82 10 1234 5678")              # "010-1234-5678"
await pii.mask(ctx, text, patterns=patterns.PATTERNS)
```

Checks are on the format only; a number that passes may not have been issued.

## Locale: `cn`

```python
from motif.packs.cn import identifier, phone

identifier.validate("11010119900307125x", "resident").value  # "11010119900307125X"
identifier.mask("110101199003071233", "resident")            # "**************1233"
identifier.detect("代码 91110108MA01ABCDEN")                  # found IDs and credit codes with their checks
phone.format("+86 138-1234-5678")                             # "138 1234 5678"
phone.format("010-62345678", international=True)             # "+86 10 6234 5678"
```

Resident ID numbers (GB 11643) and unified social credit codes (GB 32100) are checked by their
check character; `cn.profile` masks resident, phone, credit code and passport numbers.

## Locale: `us`

```python
from motif.packs.us import identifier, phone, routing

identifier.validate("123456789", "social").value     # "123-45-6789"
identifier.validate("666-12-3456", "social").reason  # "area 666 is never issued"
identifier.mask("123-45-6789", "social")             # "***-**-6789"
phone.format("+1 202.555.0123")                      # "(202) 555-0123"
routing.validate("123456780").valid                  # True
```

Social Security numbers, ITINs and EINs are checked against the ranges never issued, routing
numbers by their 3-7-1 check digit, phone numbers by the NANP rules. `us.profile` masks hyphenated
SSNs, ITINs and EINs and NANP phone numbers.
## Japanese: `ja` and `jp`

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
await normalize.normalize(ctx, text, steps=ja.text.STEPS)  # ウ゛ becomes ヴ, not ウ and a space
await pii.mask(ctx, text, patterns=jp.patterns.PATTERNS)
```

`ja` reads kanji and 大字 numerals, eras from 明治 (dates from 1873, when Japan took up the
Gregorian calendar) to 令和 with 元年, and `R6.4.1`. `キロ` alone and `来週日曜日` give no
answer, since each has two readings. `jp` checks 個人番号 and 法人番号 by their check digits
and gives telephone numbers in E.164; a landline outside 03 and 06 is hyphenated only when
its area code is set apart.

## Domain: `finance`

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

Rates are fractions. Money is rounded half up to `places` (2 by default, 0 for KRW), and the
last row of a schedule clears the balance. `RepaymentVerifier` and `InterestVerifier`
recompute released figures before a release passes.

## Format: `hwpx`

```python
from motif.agent.blocks import document
from motif.agent.sdk import Runtime
from motif.packs.hwpx import HwpxParser, table, text

text.extract(data)   # one line per paragraph or table row
table.extract(data)  # tables as rows of cell strings

parser = HwpxParser()
runtime = Runtime.development(providers=[parser])
async with runtime.run("read") as ctx:
    parsed = await document.parse(ctx, data, provider=parser, media_type="application/hwp+zip")
```

Only paragraphs and tables of the body are read. Text marked as a tracked deletion is left out,
and in `text.extract`, as in `table.extract`, a column covered by a merged cell stays empty.
`document.parse` takes a source of at most 4 MiB and gives at most 100 pages of at most 100,000
characters each, whichever parser reads it. Each section starts a page, and a longer section goes
on to the next pages, cut at a line end where one fits; a document that needs more than 100 pages
is refused.

## Format: `pdf`

```python
from motif.agent.blocks import document
from motif.agent.sdk import Runtime
from motif.packs.pdf import PdfParser, form, metadata, outline, text

text.extract(data, first=2, last=3)      # PageText(number, text) per page; layout=True keeps columns
metadata.extract(data)                   # title, author, dates as datetime, page count, encrypted
form.extract(data)                       # FormField(name, kind, value) per AcroForm field
outline.extract(data)                    # Bookmark(title, level, page) in reading order
text.extract(locked, password="secret")  # an encrypted PDF is refused without its password

parser = PdfParser()
runtime = Runtime.development(providers=[parser])
async with runtime.run("read") as ctx:
    parsed = await document.parse(ctx, data, provider=parser, media_type="application/pdf")
```

The pack reads PDFs with pypdf (BSD, pure Python). It never fetches external resources, runs
JavaScript or calls an external decoder. Each PDF page is one `document.parse` page, and
`PdfParser(password=..., executor=...)` opens an encrypted PDF and can run in a process pool.
The pack's functions and tools read a PDF of up to 32 MiB and 2,000 pages, a decoded stream of up
to 8 MiB, decoded content of up to 64 MiB per call, a page's text of up to 100,000 characters and
a call's text of up to 1,000,000. Through `document.parse` the source is at most 4 MiB and
`PdfParser` reads at most 100 pages. A malformed or oversized PDF raises `ValueError`. The tools refuse encrypted PDFs, so a password never becomes a
tool argument.
## Protocol: `iso20022`

```python
from motif.packs.iso20022 import TotalsVerifier, amount, totals
from motif.packs.iso20022.identifier import bic, iban, lei
from motif.packs.iso20022.message import initiation, kind, statement, status, transfer

iban.validate("GB82 WEST 1234 5698 7654 32")  # valid; the value is "GB82WEST12345698765432"
bic.validate("COBADEFFXXX").valid              # valid: 8 or 11 characters
lei.validate("529900T8BM49AURSDO55").valid     # valid: the check digits match
amount.validate("1.5", "JPY").reason           # reason: "JPY has 0 decimal places"

kind.parse(data)                  # kind and version from the namespace
message = initiation.parse(data)  # group header, payment batches, transfers
totals.reconcile(message)         # empty when NbOfTxs and CtrlSum agree
initiation.encode(message)        # pain.001 XML bytes (versions 03 and 09)
transfer.parse(data)              # pacs.008 interbank transfers
statement.parse(data)             # camt.053 balances and entries, CRDT or DBIT
status.parse(data)                # pain.002 status of the group, payments and transactions
verifier = TotalsVerifier("payment.totals")  # recomputes released XML
```

pain.001 (03, 08–11), pacs.008 (02, 08–10), camt.053 (02, 04, 06, 08, 10) and pain.002
(03, 10, 11) are read; other namespaces are refused. XML is read without DOCTYPE or entities, up to
16 MiB, 500,000 elements and 32 levels. Amounts are `Money` with `Decimal` amounts, and dates are
`date` or `datetime`. `CtrlSum` is read as the schema's DecimalNumber: up to 18 digits and 17
decimal places. Encoding refuses totals that do not reconcile, text with characters XML 1.0 does not
allow, IBAN, BIC, LEI or amounts that do not validate, and in version 03 a BIC outside that
version's older pattern (such as `DEUTDE01`).
## Format: `xlsx`, `docx`, `pptx`

```python
from motif.packs import docx, pptx, xlsx

xlsx.sheet.extract(data)                 # sheets of typed cells: str, Decimal, bool, date, ...
xlsx.sheet.extract(data, formulas=True)  # with the text of each formula
xlsx.table.extract(data)                 # each sheet as rows of values
docx.body.extract(data)                  # paragraphs with style, heading and list level, and tables
docx.text.extract(data)                  # one line per paragraph or table row
pptx.slide.extract(data, notes=True)     # title, text frames and tables of each slide, and speaker notes
pptx.table.extract(data)                 # tables as rows of cell strings

parser = pptx.PptxParser(notes=True)  # also xlsx.XlsxParser(), docx.DocxParser()
```

Spreadsheet numbers are `Decimal`, never `float`. A number shown in a date format is a `date`,
`datetime` or `time` in the workbook's 1900 or 1904 date system, a formula gives the value saved
with it, and a merged range keeps its value at its top-left cell. For `document.parse` a sheet and
a section each start a page and go on to the next pages past 100,000 characters, as with `hwpx`; a
slide is one page. As with `hwpx`, only the body of a document is read, not headers, footers,
footnotes, comments or text boxes, and macros are never run. Speaker notes are read only with
`notes=True`, which the `pptx` tools always set. The four packs `hwpx`, `xlsx`, `docx` and `pptx`
read a file of up to 32 MiB with up to 4,096 archive entries, a part of up to 16 MiB, up to 64 MiB
uncompressed in all and up to 500,000 XML elements and 1,000,000 attributes, without DOCTYPE or
entity declarations.

## Integration: `dart`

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

The key comes from `KeyTransport(key)` or `DART_API_KEY`. Requests go through `http.client(ctx, "dart")` and are audited as service calls,
so each one is permission-checked and audited, and the key is added after that, so it never
reaches the audit. The app does not close a transport it was given: call `aclose()`.

## Integration: `ecos`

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

ECOS is the Bank of Korea statistics service. The key comes from `KeyTransport(key)` or `ECOS_API_KEY`;
ECOS takes it as a path segment, which the transport adds after the audit like the other keys.
`series.fetch` reads `StatisticSearch`, `indicator.fetch` `KeyStatisticList`, `table.fetch`
`StatisticTableList` and `item.fetch` `StatisticItemList`. Values are `Decimal`, and a blank value is `None`.

## Integration: `kosis`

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

The key comes from `KeyTransport(key)` or `KOSIS_API_KEY`. `data.fetch` reads
`statisticsParameterData.do` for one table, with `start` and `end` or the `latest` periods;
`table.fetch` searches tables by words. `value` is `None` when the cell is not a plain number,
and `text` keeps what KOSIS sent.

## Integration: `business`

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

The National Tax Service status and authenticity calls on data.go.kr. The decoded service key comes
from `KeyTransport(key)` or `DATA_GO_KR_SERVICE_KEY`. Each number's check digit is checked before
the call (`business.number.validate`), and at most 100 numbers go in one call.
## Governance: `privacy`, `antimoneylaundering`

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

Both packs are decision aids, not legal advice: verify each judgment against the law in force
before acting on it. Each judgment names the rule ids it applied and the articles behind them, and
reads the rules in force on the given day. The one-year inactive account rule of the former
Personal Information Protection Act applies only from 2020-08-05 to 2023-09-14, and it let the
data be destroyed or stored apart (`"destroy_or_separate"`). Periods run from the day after the
start (Civil Act 157, 160). Tax books are kept 5 years, or 7 for offshore transactions
(`offshore_tax_book`). The telecommunication record periods (12 months, 6 for local and long
distance calls, 3 for internet logs) are minimums and bind only telecommunications business
operators.

For each customer and business day, cash paid and cash received are summed separately. The
customer key should be an identifier derived from the real-name number; it is read with Unicode
NFKC and its white space collapsed, so `"A "` and `"A"` are one customer. Foreign currency cash is
not counted and is listed under `excluded`; give it in its own currency, not converted to KRW. A
reportable total is due 30 days after the transaction day (`due`), not moved off weekends or
public holidays, so it is never later than the law's. A suspicious transaction report has no
threshold, so the caller states the grounds. `RetentionVerifier` and `CurrencyVerifier` recompute
released judgments.
