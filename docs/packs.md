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

Each pack is its own distribution, released with the core at the same version. Pick packs as
extras of the core; the import path stays `motif.packs.<pack>`.

| Pack | Install | Distribution |
|---|---|---|
| `ko` | `pip install "motif-agent[ko]"` | `motif-pack-ko` |
| `zh` | `pip install "motif-agent[zh]"` | `motif-pack-zh` |
| `en` | `pip install "motif-agent[en]"` | `motif-pack-en` |
| `kr` | `pip install "motif-agent[kr]"` | `motif-pack-kr` |
| `finance` | `pip install "motif-agent[finance]"` | `motif-pack-finance` |
| `hwpx` | `pip install "motif-agent[hwpx]"` | `motif-pack-hwpx` |
| `dart` | `pip install "motif-agent[dart]"` | `motif-pack-dart` |
| `iso20022` | `pip install "motif-agent[iso20022]"` | `motif-pack-iso20022` |

Combine them (`motif-agent[ko,kr,finance]`) or take every pack with `motif-agent[all]`.
`motif-agent pack list` shows the installed packs.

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
(`next Friday`, `3/5`, `星期五`) gives `None`, and `date.resolve` asks the model if one is given.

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

Each section is one page. Only paragraphs and tables of the body are read.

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
`date` or `datetime`. Encoding refuses totals that do not reconcile and IBAN, BIC, LEI or amounts
that do not validate.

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
