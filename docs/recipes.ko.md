# 표준 레시피

<p align="right"><a href="recipes.md">English</a> · <b>한국어</b></p>

레시피는 문서 추출과 근거 기반 답변처럼 자주 쓰는 작업을 [표준 블록](https://motif-agent.github.io/motif-doc/#blocks)으로 조합한 비동기 함수입니다. 에이전트 안에서 호출하면 공급자 호출은 활성 컨텍스트를 사용합니다. 결과와 근거는 애플리케이션에서 송출 게이트에 제출합니다.

| 하려는 일 | 사용할 것 |
|---|---|
| 내 문서로 답하고 모든 주장에 원문 그대로의 인용을 단다 | `grounded_rag.answer_from_sources` |
| 여러 색인을 한 번에 검색하고 그중 하나가 실패해도 계속한다 | `hybrid_search.hybrid_search` |
| 긴 문서에서 항목을 읽고 각 값을 찾은 위치를 남긴다 | `document_extraction.extract_document` |
| 여러 대화 턴에 걸쳐 필수 값을 모은다 | `slot_filling.fill_slots` |
| 정책이 허용하는 읽기 전용 SQL로 질문에 답한다 | `safe_sql.ask_database` |
| 도구를 앞뒤로 검사하며 한 번만 실행한다 | `tool_execution.run_tool` |
| 모델 호출 한 번에 담기지 않는 문서를 요약한다 | `summarization.summarize_document` |
| 두 문서에서 어떤 항목이 다른지 말한다 | `document_comparison.compare_documents` |
| 송출 게이트가 revise라고 하는 동안 다시 작성한다 | `iterative_refinement.revise_until_released` |
| 두 레코드 집합을 맞춰 보고 모든 차이를 나열한다 | `reconcile` 블록 |

레시피마다 작은 결과 타입을 따로 돌려줍니다. 모두 송출할 JSON 값인 `value`와 권장 검증기가 확인에
쓰는 `evidence`를 가지므로 송출는 늘 같은 한 줄입니다.

```text
return await ctx.release(result.value, evidence=result.evidence)
```

## 세 가지 사용 수준

1. **레시피를 그대로 쓴다.** 입력과 공급자만 넘기면 되고, 기본값은 시험으로 확인한 값입니다.
2. **일부를 재사용한다.** `hybrid_search`와 `answer_from_documents`는 `answer_from_sources`의 두
   절반입니다. 그 사이에 직접 만든 필터, 순위, 업무 규칙을 넣습니다.
3. **블록을 직접 조합한다.** 레시피는 블록 호출 몇 개입니다. 소스를 예제로 읽고 복사해 필요한 단계만
   바꾸세요. 런타임은 레시피를 전혀 알지 못합니다.

레시피 기반 클래스, 레지스트리, DSL, 모든 레시피가 공유하는 결과 타입은 없습니다.

## 예제 준비

예제는 오프라인으로 돌아갑니다. `llm`은 실제 모델 대신입니다. 애플리케이션에서는 클라이언트를
`chat_model("llm", your_chat_function)`으로 감싸거나 아무 `ModelProvider`나 넘기세요. 예제는 이 순서로
실행되며 아래 이름을 함께 씁니다.

```python
import asyncio
import sqlite3
from collections.abc import Mapping
from typing import Any

from motif.agent.blocks import json_value
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.blocks.repository.search import Document, SearchProvider, SearchRequest

POLICIES = [
    Document("refund", "Unused items can be refunded within 14 days of delivery."),
    Document("shipping", "Orders ship within 2 business days."),
]


async def keyword_search(request: SearchRequest) -> list[Document]:
    words = set(request.query.lower().strip("?").split())
    hits = [d for d in POLICIES if words & set(d.text.lower().rstrip(".").split())]
    return hits[: request.limit]


async def offline_llm(request: ModelRequest) -> Mapping[str, Any]:
    task = request.parameters.get("task")
    if task == "answer":
        first = request.input["documents"][0]
        quote = first["text"].rstrip(".")
        citation = {"evidence_id": first["id"], "quote": quote}
        return {"text": quote, "claims": [{"text": quote, "citations": [citation]}]}
    if "sql" in request.response_schema["properties"]:
        return {"sql": "SELECT status, COUNT(*) AS orders FROM orders GROUP BY status LIMIT 10"}
    return {"entities": []}


policies = SearchProvider("policies", keyword_search)
llm = ModelProvider("llm", offline_llm)
```

## Grounded RAG

**문제.** 문서로 답하려면 검색하고, 결과를 합치고, 컨텍스트를 예산에 맞추고, 주장마다 원문 인용을 다는
답을 요청하고, 인용이 맞지 않으면 다시 묻고, 모델이 본 컨텍스트를 그대로 송출 근거로 넘겨야 합니다.
한 단계라도 빠지면 근거 없는 답이 나가거나 검증기가 대조할 것이 없습니다.

**쓸 때**: 지식 기반, FAQ, 규정 질의응답, 여러 문서에 걸친 질의응답. **쓰지 않을 때**: 자유로운
요약이나 작성(`generate`), 답이 데이터베이스의 숫자일 때(`safe_sql`).

```python
from motif.agent.blocks.generate import CitationVerifier
from motif.agent.recipes.grounded_rag import answer_from_sources
from motif.agent.sdk import Context, ReleaseResult, Runtime, agent


@agent(requires=["answer.cited"])
async def ask(ctx: Context, question: str) -> ReleaseResult:
    found = await answer_from_sources(ctx, question, [policies], model=llm)
    return await ctx.release(found.value, evidence=found.evidence)


runtime = Runtime.development(
    providers=[policies, llm], agents=[ask], verifiers=[CitationVerifier("answer.cited")]
)


async def main() -> None:
    for number, question in enumerate(["Can unused items be refunded?", "Gift cards?"]):
        async with runtime.run(f"rag-{number}") as ctx:
            result = await ask(ctx, question)
        text = None if result.value is None else result.value["text"]
        print(result.decision, result.reason, text)


asyncio.run(main())
```

```text
release ok Unused items can be refunded within 14 days of delivery
block failed:answer.cited None
```

두 번째 질문은 아무것도 찾지 못합니다. 레시피는 모델을 부르지 않고 답을 보류하며(`text`는 `None`,
`claims`는 빈 목록), `CitationVerifier`는 주장이 없는 답을 실패로 판정하므로 게이트가 막습니다.
"찾지 못했습니다" 응답이 필요하면 애플리케이션이 직접 송출하세요. 레시피가 대신 정하지 않습니다.

**흐름.** `hybrid_search`(소스별 `retrieve` 병렬 실행, `ranking.merge`, 선택적 `rerank`) →
`context.pack` → `answer`.

**입력과 기본값.** `question`, `sources`, `model`은 필수입니다. 문서 `limit=5`개, 컨텍스트
`budget=6000`자(`answer_from_documents`에서는 `measure=`로 토큰을 셀 수 있음), 인용이 틀린 답을 한 번
다시 묻는 `attempts=2`, `reranker=None`, `weights=None`, 소스별 `timeout=None`, `require_all=False`.

**결과.** `GroundedAnswer`: `answer`(`answer` 블록 결과), `documents`(모델이 본 컨텍스트 그대로),
`dropped`(들어가지 못한 문서와 이유), `failures`(실패한 소스), `text`, `abstained`, `cited`, `value`,
`evidence`.

**실패.** 실패하거나 시간을 넘긴 소스는 `failures`에 남고 나머지로 답합니다(`require_all=True`면 예외).
모든 소스가 실패하면 `SearchFailed`입니다. 등록되지 않은 경로는 `MediationDenied`로 올라가며 실패한
소스로 취급하지 않습니다. 계속 잘못 인용하는 모델은 `attempts` 뒤 `AnswerInvalid`를 냅니다. 취소는
삼키지 않습니다.

**검증.** `CitationVerifier("answer.cited")`가 송출된 근거에 대해 모든 인용을 결정적으로 확인합니다.
근거를 벗어난 내용이 없는지 모델이 판정해야 하면 `GroundingVerifier(dimension, judge, field="text")`를
더하세요. 어떤 차원을 요구할지는 애플리케이션 정책이 정합니다.

**일부 재사용(수준 2).**

```python
from motif.agent.recipes.grounded_rag import answer_from_documents
from motif.agent.recipes.hybrid_search import hybrid_search


async def main() -> None:
    async with Runtime.development(providers=[policies, llm]).run("rag-level-2") as ctx:
        found = await hybrid_search(ctx, "how fast do orders ship", [policies], limit=3)
        allowed = [document for document in found.documents if document.id != "refund"]
        grounded = await answer_from_documents(ctx, "Shipping time?", allowed, model=llm)
    print([document.id for document in grounded.cited], found.failures)


asyncio.run(main())
```

```text
['shipping'] ()
```

## Hybrid Search

`hybrid_search(ctx, query, sources, *, limit=5, candidates=None, weights=None, reranker=None,
minimum_score=None, timeout=None, require_all=False)`는 모든 소스를 동시에 검색하고, 소스마다
`candidates`개(기본 `4 * limit`)를 받아 상호 순위 융합(RRF)으로 합치며(소스가 하나면 원래 순서와 점수를
유지), 재순위 모델이 있으면 다시 정렬해 `SearchResults(documents, failures)`를 돌려줍니다. 인자는
어떤 소스에 묻기 전에 모두 검사하고, 잘못된 인자는 `ValueError`를 냅니다. 소스 호출이 시간을 넘기거나,
형식이 잘못된 응답을 돌려주거나, `motif.agent` 밖에서 정의한 오류(`KeyError`, `ConnectionError` 같은
내장 오류 포함)를 내면 그 소스는 실패로 보고 `failures`에 남기며, 나머지 소스로 계속 답합니다. 모든
소스가 실패하면 `SearchFailed`를 냅니다. 재순위 모델 호출이 같은 식으로 실패하면 융합 순서를 쓰고
`failures`에 남깁니다. motif 자체 오류(중재, 정책, 런타임)는 그대로 올라가며, 재순위 모델이 받을 수
없는 후보(본문 32,768자 초과 또는 식별자 256자 초과)도 재순위 모델을 부르기 전에 `ValueError`를
냅니다. `require_all=True`이면 첫 실패를 그대로 냅니다. 블록 주석 `search=complete|partial`로 추적에서
품질이 떨어진 검색을 볼 수 있습니다.

## Document Extraction

**문제.** 긴 문서에서 항목을 읽으려면 문서를 나누고, 모델을 넘치게 하지 않으면서 조각마다 병렬로 추출하고,
각 값을 페이지와 위치로 되돌리고, 겹치는 조각의 중복을 없애고, 빠지거나 서로 다른 값을 알아채야 합니다.
원문으로 되짚을 수 없는 값은 송출하면 안 됩니다.

**쓸 때**: 청구서, 계약서, 서식, 보고서, 메일 본문. **쓰지 않을 때**: 문서 전체 분류(`classify`),
자유 형식 요약.

```python
from motif.agent.blocks.extract import EntityType, SpanInSourceVerifier
from motif.agent.recipes.document_extraction import extract_document

INVOICE = EntityType("invoice", "invoice number", patterns=[r"INV-\d{4}"])
TOTAL = EntityType("total", "amount due", patterns=[r"\d[\d,]*\.\d{2} USD"])
DUE = EntityType("due", "payment due date", patterns=[r"\d{4}-\d{2}-\d{2}"])


@agent(requires=["invoice.in_source"])
async def read_invoice(ctx: Context, text: str) -> ReleaseResult:
    fields = await extract_document(ctx, text, [INVOICE, TOTAL, DUE], model=llm)
    return await ctx.release(fields.value, evidence=fields.evidence)


runtime = Runtime.development(
    providers=[llm],
    agents=[read_invoice],
    verifiers=[SpanInSourceVerifier("invoice.in_source", source_field=None)],
)


async def main() -> None:
    text = "Invoice INV-0042. Total 1,200.00 USD. Late fee 30.00 USD."
    async with runtime.run("invoice-1") as ctx:
        result = await read_invoice(ctx, text)
    print(result.decision, result.value["values"])
    print("missing:", result.value["missing"], "conflicting:", result.value["conflicting"])


asyncio.run(main())
```

```text
release {'due': [], 'invoice': ['INV-0042'], 'total': ['1,200.00 USD', '30.00 USD']}
missing: ['due'] conflicting: ['total']
```

`total`은 서로 다른 값으로 두 번 맞았으므로 `conflicting`에 들어가고 `text_of("total")`은 `None`입니다.
레시피는 어느 쪽이 맞는지 추측하지 않습니다. `due`는 필수(`required=`로 따로 정하지 않으면 모든 항목이
필수)인데 찾지 못했습니다.

**흐름.** `chunk` → 조각별 `extract`(`ctx.parallel(..., limit=concurrency)`) → 위치를 페이지 기준으로
변환 → 중복 제거 → 빠진 항목과 충돌 항목 정리.

**입력과 기본값.** `source`는 텍스트, 검색 `Document`, `document.parse`가 만든 `ParsedDocument`입니다
(바이트라면 먼저 `document.parse`를 부르세요). `fields`는 `EntityType`이며, 항목에 붙인 패턴은 모델보다
먼저 결정적으로 맞춰 보고, 모든 항목에 패턴이 있으면 모델이 없어도 됩니다. `required=None`(전부),
`multiple=()`(값이 여러 개일 수 있는 항목), `chunk_size=4000`, `overlap=200`, `concurrency=4`,
`attempts=2`.

**결과.** `DocumentFields`: `values`(항목별 서로 다른 텍스트), `found`(`evidence_id`, `start`, `end`,
`found_by`, `confidence`를 가진 `FieldValue`), `missing`, `conflicting`, `sources`(페이지마다 근거 문서
하나), `complete`, `text_of(field)`, `value`, `evidence`.

**검증.** `SpanInSourceVerifier(dimension, source_field=None)`은 근거에서 페이지를 읽어 송출된 모든
위치를 해당 페이지와 대조합니다. 모델이 지어낸 값은 그 전에 `extract`가 거부하고 `attempts`번까지 다시
묻습니다.

**비용.** 조각마다 모델 호출 한 번, 패턴만 쓰면 0번입니다. 35,000자 문서는 조각 10개입니다. 값은 유니코드와
공백을 정규화하고 대소문자를 접은 뒤 비교합니다.

## Slot Filling

**문제.** 대화는 여러 턴에 걸쳐 필수 값을 모아야 합니다. 메시지마다 값을 찾고, 변환하고(날짜, 전화번호),
이전 값을 유지하고, 정정을 받아들이고, 아직 없는 것만 묻고, 사용자가 말한 두 값 중 하나를 몰래 고르지
않아야 합니다.

```python
from datetime import date, timedelta

from motif.agent.blocks.clarify import Slot
from motif.agent.blocks import date as dates
from motif.agent.blocks.state import DialogueState
from motif.agent.recipes.slot_filling import fill_slots

FIELDS = [
    EntityType("phone", "mobile number", patterns=[r"01\d-\d{3,4}-\d{4}"]),
    EntityType("visit", "visit date", patterns=[r"\d{4}-\d{2}-\d{2}", "내일", "모레"]),
]
REQUIRED = [Slot("phone", "Which number can we call?"), Slot("visit", "Which day suits you?")]


def relative_day(text: str, today: date) -> date | None:
    offset = {"내일": 1, "모레": 2}.get(text.strip())
    return None if offset is None else today + timedelta(days=offset)


async def visit_day(ctx: Context, text: str) -> str | None:
    resolved = await dates.resolve(ctx, text, today=date(2026, 11, 30), rules=relative_day)
    return None if resolved.value is None else resolved.value.isoformat()


async def main() -> None:
    state = DialogueState({})
    async with Runtime.development().run("booking") as ctx:
        for message in ["Hi, I'd like to visit", "010-1234-5678, 내일 please"]:
            turn = await fill_slots(
                ctx, message, state, fields=FIELDS, required=REQUIRED, readers={"visit": visit_day}
            )
            state = turn.state
            print(turn.complete, turn.questions, dict(turn.slots))


asyncio.run(main())
```

```text
False ('Which number can we call?',) {}
True () {'phone': '010-1234-5678', 'visit': '2026-12-01'}
```

**흐름.** 메시지에 `extract` → 슬롯마다 값 하나(서로 다른 값 두 개면 미해결 `conflicting_values`) →
슬롯별 선택적 reader(`None`을 돌려주면 미해결 `unreadable`) → `state.track` → 미해결 슬롯을 먼저 묻는
`clarify`.

**날짜 규칙.** 예제의 `relative_day`는 두 단어만 압니다. 한국어 날짜 표현 전체는 `ko` 팩의 `ko.date.resolve`를 `rules`로 넘기면 됩니다(`pip install 'motif-agent[ko]'`).

**입력과 기본값.** `fields`(`EntityType`), `required`(물을 질문을 담은 `clarify`의 `Slot`), 패턴으로
충분하면 `model=None`, `readers={}`(비동기 `(ctx, text) -> JSON 값 또는 None`), 턴마다 질문 `limit=1`개,
`attempts=2`.

**결과.** `SlotTurn`: `state`(다음 턴에 넘길 상태), `updated`, `unresolved`(슬롯 → 이유),
`clarification`, `questions`, `complete`, `slots`.

## Safe Text-to-SQL

**문제.** 질문은 모델을 거쳐야만 SQL이 되므로, SQL은 실행 전에 정책으로 검사하고, 실행하는 곳에서 다시
검사하고, 행 수를 제한하고, 송출 때 정책을 검증할 수 있도록 SQL과 함께 내보내야 합니다.

```python
from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery
from motif.agent.blocks.sql import SqlPolicy, SqlPolicyVerifier
from motif.agent.recipes.safe_sql import ask_database

POLICY = SqlPolicy(
    frozenset({"orders"}),
    dialect="sqlite",
    columns={"orders": frozenset({"id", "status"})},
    maximum_limit=100,
)
database = sqlite3.connect(":memory:")
database.executescript(
    "CREATE TABLE orders (id INTEGER, status TEXT);"
    "INSERT INTO orders VALUES (1, 'paid'), (2, 'paid'), (3, 'refunded');"
)


async def run_query(query: SqlQuery) -> Mapping[str, Any]:
    cursor = database.execute(query.sql)
    rows = cursor.fetchmany(query.maximum_rows)
    return {"columns": [c[0] for c in cursor.description], "rows": [list(r) for r in rows]}


warehouse = SqlProvider("warehouse", run_query)


@agent(requires=["report.sql"])
async def report(ctx: Context, question: str) -> ReleaseResult:
    found = await ask_database(ctx, question, model=llm, source=warehouse, policy=POLICY)
    return await ctx.release(found.value, evidence=found.evidence)


runtime = Runtime.development(
    providers=[llm, warehouse], agents=[report], verifiers=[SqlPolicyVerifier("report.sql", POLICY)]
)


async def main() -> None:
    async with runtime.run("report-1") as ctx:
        result = await report(ctx, "How many orders per status?")
    print(result.decision, result.value["rows"], "truncated:", result.value["truncated"])


asyncio.run(main())
database.close()
```

```text
release [['paid', 2], ['refunded', 1]] truncated: False
```

**흐름.** `sql.generate`(정책 검사, `attempts=2`번 재시도) → `sql.query`(정책 재검사, 잘림 여부를 정확히
알도록 `maximum_rows + 1`행 조회) → `QueryAnswer`.

**입력과 기본값.** `model`, `source`, `policy`는 필수입니다. `schema=`가 없으면 정책의 테이블과 컬럼을
모델에 알려 줍니다. `maximum_rows=100`.

**결과.** `QueryAnswer`: `sql`, `rows`, `truncated`, `empty`, `records()`, `value`, `evidence`. 정책이
금지한 SQL은 `SqlInvalid`를 내고 데이터베이스에 닿지 않습니다. 데이터베이스 오류는 그대로 올라가며 빈 답으로
바뀌지 않습니다.

**검증.** `SqlPolicyVerifier(dimension, POLICY)`가 송출된 SQL을 다시 검사합니다. 합계는 `calculate`로
계산하고 `CalculationVerifier`를 더하세요.

## Controlled Tool Execution

**문제.** 부작용이 있는 도구는 실행 전에 검사하고, 같은 효과 id로는 한 번만 실행하고, 결과를 알 수
없으면 그대로 알리고, 에이전트나 모델이 보기 전에 출력을 검사해야 합니다.

```python
from motif.agent.blocks.guardrail import GuardrailDecision, PatternCheck
from motif.agent.recipes.tool_execution import run_tool
from motif.agent.sdk import register


@register("payments", "refund", key_scope="explicit")
async def refund(order_id: str, amount: str) -> dict[str, str]:
    return {"order_id": order_id, "refunded": amount}


LARGE_AMOUNT = PatternCheck(
    "large-amount", [r"^\d{4,}$"], reason_code="needs_approval", decision=GuardrailDecision.REVIEW
)


async def main() -> None:
    async with Runtime.development(registered=[refund]).run("refunds") as ctx:
        for order_id, amount in [("A-1", "30"), ("A-2", "5000")]:
            run = await run_tool(
                ctx,
                {"refund": refund},
                "refund",
                {"order_id": order_id, "amount": amount},
                effect_id=f"refund-{order_id}",
                input_checks=[LARGE_AMOUNT],
            )
            print(run.outcome, run.value["result"], run.value["findings"])


asyncio.run(main())
```

```text
completed {'order_id': 'A-1', 'refunded': '30'} []
not_run None [{'check': 'large-amount', 'reason': 'needs_approval', 'stage': 'tool_input'}]
```

**흐름.** 도구 이름과 인자에 `guardrail(stage="tool_input")` → 효과 저널을 거치는 `tool.dispatch` →
결과에 `guardrail(stage="tool_output")`. 등록된 도구는 `effect_id`가 없으면 선언된 키를 쓰고, 블록이나
에이전트는 `effect_id`를 받지 않습니다.

**결과.** `ToolRun`의 `outcome`: `completed`, `not_run`(입력 검사가 막음: block, revise, review),
`unconfirmed`(`ToolOutcomeUnconfirmed`: 실행됐을 수 있으니 같은 효과 id로 다시 시도하기 전에 해결),
`withheld`(실행됐지만 출력 검사가 결과를 막았거나 출력 검사가 실패함. 결과는 `result`와 `value`
모두에서 빠짐. 실행됐다는 사실은 효과 저널에 남음).
`may_have_run`은 `not_run`을 뺀 모든 경우에 참입니다.

**하지 않는 일.** 허가, 승인, 효과 저널은 코어에 남습니다. 정책이 금지한 경로는 거부되고, 같은 효과 id를
두 번 쓰면 `EffectIdConflict`입니다. `review` 결과는 아무것도 승인하지 않으니 승인 흐름으로 넘기세요.

**커널에서 강제하는 프로필 기준.** 프로필 `guardrail.baseline`의 결정적 검사(`PatternCheck`, `LengthCheck`,
`deterministic = True`를 선언한 검사)는 모든 도구 호출에서 커널이
`{"tool": "<resource>.<action>", "arguments": ...}`에 대해 다시 실행합니다. 그래서 `tool.dispatch`나 등록된
도구를 직접 불러도 건너뛸 수 없고, 실행 전에 `guardrail_refused:<check_id>`로 거부됩니다. `ModelCheck`는
`guardrail`과 `run_tool` 안에서만 실행됩니다.

## Document Summarization

`summarize_document(ctx, source, *, model, maximum_length=None, chunk_size=4000,
group_size=8, concurrency=4, attempts=2)`는 조각마다 요약하고(`concurrency`로 제한), 부분 요약을 순서대로
`group_size`개씩 합치기를 하나가 남을 때까지 되풀이합니다. `maximum_length`는 마지막 단계에 적용됩니다.
`Summary`에는 `text`, `parts`, `sources`(조각), `rounds`, `value`, `evidence`가 있습니다. 요약은 자유
텍스트이므로 조각을 근거로 `GroundingVerifier(dimension, judge, field="text")`를 권합니다. 호출 수는 조각마다
한 번에 부분 요약 `group_size`개마다 약 한 번을 더한 값입니다.

## Document Comparison

```python
from motif.agent.recipes.document_comparison import compare_documents

RATE = EntityType("rate", "interest rate", patterns=[r"\d+(?:\.\d+)?%"])
TERM = EntityType("term", "loan term", patterns=[r"\d+ months"])


async def main() -> None:
    draft = "The loan runs 12 months at 4.5% interest."
    signed = "The loan runs 12 months at 5% interest."
    async with Runtime.development().run("compare-1") as ctx:
        compared = await compare_documents(ctx, draft, signed, [RATE, TERM])
    for field in compared.fields:
        print(field.field, field.status, field.left, field.right)


asyncio.run(main())
```

```text
rate different ('4.5%',) ('5%',)
term same ('12 months',) ('12 months',)
```

`compare_documents`는 두 문서에서 같은 항목을 `extract_document`로 (병렬로) 읽고 항목마다 서로 다른 값을
비교합니다: `same`, `different`, `only_left`, `only_right`, `missing`. `value`에는 양쪽 위치가, `evidence`에는
두 문서가 담기므로 `SpanInSourceVerifier(dimension, source_field=None)`가 인용한 모든 값을 확인합니다.

## Iterative Refinement

```python
import json
from collections.abc import Sequence

from motif.agent.recipes.iterative_refinement import revise_until_released
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationResult, verifier


@verifier("reply.short", uses_evidence=False)
def short_reply(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if len(json.loads(subject.content)["text"]) <= 20:
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("too_long", "text"),))


async def draft_reply(feedback: tuple[Diagnostic, ...]) -> dict[str, str]:
    if any(diagnostic.code == "too_long" for diagnostic in feedback):
        return {"text": "Refunds: 14 days."}
    return {"text": "Unused items can be refunded within 14 days of delivery."}


runtime = Runtime.development(
    verifiers=[short_reply], require=["reply.short"], revisable=["reply.short"]
)


async def main() -> None:
    async with runtime.run("reply-1") as ctx:
        refined = await revise_until_released(ctx, draft_reply, attempts=3)
    print(refined.release.decision, refined.rounds, refined.feedback, refined.release.value)


asyncio.run(main())
```

```text
release 2 (('too_long',),) {'text': 'Refunds: 14 days.'}
```

`revise_until_released(ctx, draft, *, evidence=(), attempts=3)`는 초안마다 `ctx.release`를 부릅니다.
`revise` 결정(정책이 수정 가능하다고 둔 차원의 실패 중 검증기가 `revisable=False`로 표시하지 않은 것.
`GuardrailVerifier`는 `block`을 그렇게 표시함)일 때만 진단을 넘겨 다시 작성하고, `release`, `block`,
`abstain`, `human_review`는 곧바로 끝냅니다. 마지막 시도는 그 결정을 그대로 돌려줍니다. 송출 결정을 두고
반복하는 일이므로 `ctx.release`를 부르는 유일한 레시피입니다. 무엇이 필요하고 무엇이 수정 가능한지는 여전히
정책이 정합니다.

## Data Reconciliation (`reconcile` 블록)

두 레코드 집합을 맞춰 보는 일은 결정적이고 모델이 없으므로 레시피가 아니라 표준 블록입니다.

```python
from motif.agent.blocks.reconcile import ReconciliationVerifier, reconcile

LEDGER = [{"id": 1, "amount": "19.99"}, {"id": 2, "amount": "5.00"}, {"id": 3, "amount": "7.50"}]
BANK = [{"id": 1, "amount": 19.99}, {"id": 2, "amount": "5.01"}, {"id": 4, "amount": "1.00"}]


@agent(requires=["ledger.reconciled"])
async def check_ledger(ctx: Context) -> ReleaseResult:
    result = await reconcile(ctx, LEDGER, BANK, key="id", tolerance={"amount": "0.001"})
    return await ctx.release(json_value(result), evidence=[LEDGER, BANK])


runtime = Runtime.development(
    agents=[check_ledger],
    verifiers=[
        ReconciliationVerifier("ledger.reconciled", key="id", tolerance={"amount": "0.001"})
    ],
)


async def main() -> None:
    async with runtime.run("ledger-1") as ctx:
        result = await check_ledger(ctx)
    print(result.decision, result.value["mismatched"])
    print("only_left:", result.value["only_left"], "only_right:", result.value["only_right"])


asyncio.run(main())
```

```text
release [{'field': 'amount', 'key': [2], 'left': '5.00', 'right': '5.01'}]
only_left: [[3]] only_right: [[4]]
```

`reconcile(ctx, left, right, *, key, fields=None, tolerance=None)`는 `matched`, `mismatched`(키, 항목,
양쪽 값), `only_left`, `only_right`, `duplicated`(한쪽에서 두 번 나온 키는 추측하지 않고 알림),
`consistent`를 돌려줍니다. 숫자는 값으로 비교하고, 항목별 `tolerance`를 주면 텍스트로 쓴 숫자도 받습니다.
`ReconciliationVerifier`는 근거로 받은 두 레코드 집합으로 결과를 다시 계산합니다. 위 송출는 레코드가
일치해서가 아니라 대조 결과가 맞아서 통과합니다. 일치가 필요하면 `consistent`를 보고 송출하세요.

## 레시피 조합하기

레시피는 함수이므로 에이전트는 평범한 파이썬으로 조합합니다. `tests/recipes/test_recipes_scenarios.py`가 다음을
송출 게이트까지 끝에서 끝으로 실행합니다.

- 개인정보를 가리고, 메시지를 분류해 경로를 정하고, 규정 질문은 `answer_from_sources`로 답하고 방문 예약은
  `fill_slots`로 받으며, 개인정보 없이 가드레일을 거쳐 송출하는 상담 에이전트
- `document.parse` → `extract_document` → `calculate`로 위치와 계산을 검증해 송출하는 청구서 에이전트
- `ask_database` → `calculate` → `template.render` 보고서 에이전트
- 한 실행 안에서 `ctx.parallel(..., limit=4)`로, 그리고 동시 실행 여러 개에 걸쳐 여러 소스에 여러 질문하기

## 블록 검사와 송출 정책

블록은 입력과 출력의 계약을 검사합니다. 예를 들어 인용문은 해당 문서에 있어야 하고 SQL은 지정한 정책을 통과해야 합니다. 송출 게이트는 별도로 활성 정책의 필수 검증 차원을 평가합니다. 필수 검증이 충분하지 않으면 후보를 보류하며, 구체적인 결정은 정책과 사유에 따라 달라집니다.

`hybrid_search`는 연결 오류, 시간 초과, 잘못된 응답을 소스 장애로 처리합니다. 호출 거부, 라벨 위반, 감사·실행 상태·보안 오류는 호출자에게 전파합니다.

## 품질 평가

`scripts/eval_recipes.py --chat module:function`은 여러분의 모델(`chat_model`로 감싼 비동기 프롬프트→응답
함수)로 레시피를 정답이 있는 사례에 돌려 인용 유효성, 답변 보류, 항목 정확도, 누락 탐지, SQL 정책 준수와 결과
정확도, 슬롯 정확도와 질문 수를 보고합니다. `--chat` 없이는 하네스만 확인하는 오프라인 참조 모델을 쓰고
`"quality_measured": false`라고 표시합니다.
