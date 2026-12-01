# Standard Recipes

<p align="right"><b>English</b> · <a href="recipes.ko.md">한국어</a></p>

A recipe is a tested composition of [standard blocks](../README.md#features) for a task
that agents need again and again: answer from documents, read fields out of a long document,
collect what a conversation still lacks, query a database safely. A recipe is not a new
runtime. It is a plain `async` function decorated with `@block`, so every call it makes
still goes through the kernel, shows up in the trace under the recipe's span, and ends at
your `ctx.release`. The release gate, the policy and the verifiers you require decide what
leaves, exactly as for code you write by hand.

| You want to | Use |
|---|---|
| answer from your documents, with every claim citing a verbatim quote | `grounded_rag.answer_from_sources` |
| search several indexes at once and survive one of them failing | `hybrid_search.hybrid_search` |
| read fields out of a long document and keep where each was found | `document_extraction.extract_document` |
| collect required values over several conversation turns | `slot_filling.fill_slots` |
| answer a question with read-only SQL your policy allows | `safe_sql.ask_database` |
| run a tool once, with checks before and after | `tool_execution.run_tool` |
| summarize a document longer than one model call | `summarization.summarize_document` |
| say which fields differ between two documents | `document_comparison.compare_documents` |
| draft again while the release gate says revise | `iterative_refinement.revise_until_released` |
| match two record sets and list every difference | the `reconcile` block |

Every recipe returns its own small result type. Each one has `value`, the JSON value to
release, and `evidence`, what the recommended verifier needs to check it, so releasing is
always the same line:

```text
return await ctx.release(result.value, evidence=result.evidence)
```

## Three ways to use them

1. **Use the recipe.** One call with the inputs and providers; the defaults are the ones the
   tests prove.
2. **Reuse part of it.** `hybrid_search` and `answer_from_documents` are the two halves of
   `answer_from_sources`. Put your own filtering, ranking or business rule between them.
3. **Compose blocks yourself.** Every recipe is a few block calls. Read its source as an
   example, copy it and change the step you need. Nothing in the runtime knows about recipes.

There is no recipe base class, registry, DSL or result type shared by all recipes.

## Setup used by the examples

The examples run offline. `llm` stands in for a real model: in an application, wrap your
client with `chat_model("llm", your_chat_function)` or pass any `ModelProvider`. The
examples run in this order and share these names.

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

**Problem.** Answering from documents takes searching, fusing, fitting the context into a
budget, asking for an answer whose claims cite verbatim quotes, retrying when a quote does not
match, and handing the exact context to the release as evidence. Leaving any step out gives
uncited answers or a verifier that has nothing to check against.

**Use it** for knowledge-base, FAQ and policy question answering, and multi-document QA.
**Do not use it** to summarize or write freely (use `generate`), or when the answer is a
number from a database (use `safe_sql`).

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

The second question finds nothing. The recipe abstains without calling the model
(`text` is `None`, `claims` is empty), and `CitationVerifier` fails an answer with no claims,
so the gate blocks it. Release an abstention yourself if your application wants a "not found"
reply; the recipe does not decide that for you.

**Flow.** `hybrid_search` (`retrieve` per source in parallel, `merge_ranked`, optional
`rerank`) → `pack_context` → `answer`.

**Inputs and defaults.** `question`, `sources`, `model` are required. `limit=5` documents,
`budget=6000` characters of context (`measure=` counts tokens instead in
`answer_from_documents`), `attempts=2` so one misquoted answer is retried, `reranker=None`,
`weights=None`, `timeout=None` per source, `require_all=False`.

**Result.** `GroundedAnswer`: `answer` (the `Answer` block result), `documents` (exactly the
context the model saw), `dropped` (what did not fit and why), `failures` (sources that failed),
`text`, `abstained`, `cited`, `value`, `evidence`.

**Failures.** A source that fails or times out is listed in `failures` and the answer is built
from the others (`require_all=True` raises instead). All sources failing raises `SearchFailed`.
A route nobody registered raises `MediationDenied`; it is never treated as a failed source. A
model that keeps misquoting raises `AnswerInvalid` after `attempts`. Cancellation is never
swallowed.

**Verification.** `CitationVerifier("answer.cited")` checks every quote against the released
evidence, deterministically. Add `GroundingVerifier(dimension, judge, field="text")` when a
model should judge that nothing goes beyond the evidence. Which dimensions are required is the
application's policy.

**Reuse a part (level 2).**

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
minimum_score=None, timeout=None, require_all=False)` searches every source at once, asks each
for `candidates` results (default `4 * limit`), fuses the rankings with reciprocal rank fusion
(the original order and scores are kept for a single source), reranks when a reranker is given
and returns `SearchResults(documents, failures)`. A failing reranker falls back to the fused
order and is listed in `failures`. The block annotates `search=complete|partial` so a trace
shows a degraded search.

## Document Extraction

**Problem.** Reading fields out of a long document means chunking it, extracting from each
chunk in parallel without flooding the model, mapping every value back to its page and offset,
removing duplicates from overlapping chunks, and noticing values that are missing or that
disagree. A value that cannot be traced to the source should not be released.

**Use it** for invoices, contracts, forms, reports and email bodies. **Do not use it** to
classify a whole document (`classify`) or to produce a free-form summary.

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

`total` matched twice with different values, so it is listed in `conflicting` and
`text_of("total")` is `None`: the recipe does not guess which one is right. `due` is required
(every field is, unless `required=` says otherwise) and was not found.

**Flow.** `chunk` → `extract` per chunk (`ctx.parallel(..., limit=concurrency)`) → offsets
mapped to the page → duplicates removed → missing and conflicting fields listed.

**Inputs and defaults.** `source` is text, a search `Document` or a `ParsedDocument` from
`parse_document` (bytes: call `parse_document` first). `fields` are `EntityType`s; patterns on
a field are matched deterministically before the model is asked, and a field list with
patterns needs no model. `required=None` (all), `multiple=()` (fields that may hold several
values), `chunk_size=4000`, `overlap=200`, `concurrency=4`, `attempts=2`.

**Result.** `DocumentFields`: `values` (distinct texts per field), `found` (`FieldValue`s with
`evidence_id`, `start`, `end`, `found_by`, `confidence`), `missing`, `conflicting`, `sources`
(one evidence document per page), `complete`, `text_of(field)`, `value`, `evidence`.

**Verification.** `SpanInSourceVerifier(dimension, source_field=None)` reads the pages from
the evidence and checks every released span against its page. A value the model invents is
refused before that, by `extract`, and retried up to `attempts` times.

**Cost.** One model call per chunk, none with patterns only; a 35,000 character document is
10 chunks. Values are compared after Unicode and whitespace normalization and case folding.

## Slot Filling

**Problem.** A conversation must collect required values over several turns: find them in each
message, convert them (a date, a phone number), keep earlier values, accept corrections, ask
only for what is still missing, and not silently pick one of two values the user gave.

```python
from datetime import date

from motif.agent.blocks.clarify import Slot
from motif.agent.blocks.resolve_date import resolve_date
from motif.agent.blocks.track_state import DialogueState
from motif.agent.recipes.slot_filling import fill_slots

FIELDS = [
    EntityType("phone", "mobile number", patterns=[r"01\d-\d{3,4}-\d{4}"]),
    EntityType("visit", "visit date", patterns=[r"\d{4}-\d{2}-\d{2}", "내일", "모레"]),
]
REQUIRED = [Slot("phone", "Which number can we call?"), Slot("visit", "Which day suits you?")]


async def visit_day(ctx: Context, text: str) -> str | None:
    resolved = await resolve_date(ctx, text, today=date(2026, 11, 30))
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

**Flow.** `extract` on the message → one value per slot (two different values: unresolved
`conflicting_values`) → optional reader per slot (returns `None`: unresolved `unreadable`) →
`track_state` → `clarify`, asking unresolved slots first.

**Inputs and defaults.** `fields` (`EntityType`s), `required` (`Slot`s from `clarify`, with the
question to ask), `model=None` when patterns suffice, `readers={}` (async
`(ctx, text) -> JSON value or None`), `limit=1` question per turn, `attempts=2`.

**Result.** `SlotTurn`: `state` (keep it for the next turn), `updated`, `unresolved` (slot →
reason), `clarification`, `questions`, `complete`, `slots`.

## Safe Text-to-SQL

**Problem.** A question becomes SQL only through a model, so the SQL must be checked against a
policy before it runs, checked again where it runs, limited in rows, and released with the SQL
so the policy can be verified at release.

```python
from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery
from motif.agent.blocks.text_to_sql import SqlPolicy, SqlPolicyVerifier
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

**Flow.** `text_to_sql` (policy check, retried `attempts=2` times) → `query_sql` (policy checked
again, `maximum_rows + 1` fetched so truncation is known exactly) → `QueryAnswer`.

**Inputs and defaults.** `model`, `source`, `policy` are required. Without `schema=`, the model
is told the tables and columns of the policy. `maximum_rows=100`.

**Result.** `QueryAnswer`: `sql`, `rows`, `truncated`, `empty`, `records()`, `value`, `evidence`.
SQL the policy forbids raises `SqlInvalid` and never reaches the database; a database error is
raised as is, never turned into an empty answer.

**Verification.** `SqlPolicyVerifier(dimension, POLICY)` re-checks the released SQL. For totals,
compute with `calculate` and add `CalculationVerifier`.

## Controlled Tool Execution

**Problem.** A tool with side effects must be checked before it runs, run at most once for a
given effect id, reported honestly when its outcome is unknown, and its output checked before
an agent or a model sees it.

```python
from motif.agent.blocks.guardrail import GuardrailDecision, pattern_check
from motif.agent.recipes.tool_execution import run_tool
from motif.agent.sdk import register


@register("payments", "refund", key_scope="explicit")
async def refund(order_id: str, amount: str) -> dict[str, str]:
    return {"order_id": order_id, "refunded": amount}


LARGE_AMOUNT = pattern_check(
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

**Flow.** `guardrail(stage="tool_input")` on the tool name and arguments → `dispatch_tool`
through the effect journal → `guardrail(stage="tool_output")` on the result.

**Result.** `ToolRun` with `outcome`: `completed`; `not_run` (an input check withheld it: block,
revise or review); `unconfirmed` (`ToolOutcomeUnconfirmed`: the tool may have run, resolve it
before retrying under the same effect id); `withheld` (it ran, but an output check withheld the
result, which stays on `result` and is left out of `value`). `may_have_run` is true for every
outcome except `not_run`.

**What it does not do.** Permits, approvals and the effect journal stay in the core: a route
the policy forbids is denied, and the same effect id twice raises `EffectIdConflict`. A
`review` finding does not approve anything; route it to your approval flow.

## Document Summarization

`summarize_document(ctx, source, *, model, maximum_length=None, chunk_size=4000,
group_size=8, concurrency=4, attempts=2)` summarizes each chunk (bounded by `concurrency`),
then combines the partial summaries in order, `group_size` at a time, until one remains;
`maximum_length` applies to the last step. `Summary` has `text`, `parts`, `sources` (the
chunks), `rounds`, `value` and `evidence`. A summary is free text, so the recommended check is
`GroundingVerifier(dimension, judge, field="text")` with the chunks as evidence. The call count
is one per chunk plus about one per `group_size` partial summaries.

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

`compare_documents` reads the same fields from both documents with `extract_document` (in
parallel) and compares the distinct values per field: `same`, `different`, `only_left`,
`only_right` or `missing`. Its `value` carries the spans of both sides and its `evidence` both
documents, so `SpanInSourceVerifier(dimension, source_field=None)` checks every value it cites.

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

`revise_until_released(ctx, draft, *, evidence=(), attempts=3)` calls `ctx.release` with each
draft. Only a `revise` decision (a failure on a dimension the policy lists as revisable) leads to
another draft, which receives the diagnostics; `release`, `block`, `abstain` and `human_review`
end the loop at once, and the last attempt keeps its decision. This is the one recipe that calls
`ctx.release`, because the release decision is what it iterates on; the policy still decides
what is required and what is revisable.

## Data Reconciliation (the `reconcile` block)

Matching two record sets is deterministic and has no model in it, so it is a standard block,
not a recipe.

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

`reconcile(ctx, left, right, *, key, fields=None, tolerance=None)` returns `matched`,
`mismatched` (key, field, both values), `only_left`, `only_right` and `duplicated` (a key seen
twice on one side is reported, never guessed), and `consistent`. Numbers compare by value;
`tolerance` per field also accepts numbers written as text. `ReconciliationVerifier` recomputes
the result from the two record sets given as evidence: the release above passes because the
reconciliation is correct, not because the records agree. Release on `consistent` if that is
what your application needs.

## Combining recipes

Recipes are functions, so an agent combines them with plain Python. `tests/recipes/test_recipes_scenarios.py`
runs these end to end through the release gate:

- a support agent that masks personal data, classifies and routes the message, answers policy
  questions with `answer_from_sources` and books visits with `fill_slots`, guarded and released
  without personal data
- an invoice agent: `parse_document` → `extract_document` → `calculate`, released with the
  spans and the arithmetic verified
- a report agent: `ask_database` → `calculate` → `render_template`
- many questions over several sources in one run with `ctx.parallel(..., limit=4)` and across
  concurrent runs

## Safety

Recipes call only blocks and `ctx`, so they cannot bypass routes, permits, policy, the effect
journal or the release gate. They never call `ctx.release` and never decide which verification
is required. Validation of block inputs and outputs (a citation must quote its document, SQL
must pass the policy) happens inside the blocks; the independent verifiers run at release and
are what the policy can require. A failed or unknown verdict still blocks.

`hybrid_search` treats only provider failures (connection errors, timeouts, malformed
responses) as a failed source. Denials, label violations, audit, run state and security
errors are raised, never turned into a partial result.

## Catalog and priorities

| Priority | Candidate | Status | Why |
|---|---|---|---|
| P0 | Grounded RAG | implemented | the most repeated flow; evidence binding is easy to get wrong by hand |
| P0 | Hybrid Search | implemented | partial failure, timeouts and fusion; reused by Grounded RAG |
| P0 | Document Extraction | implemented | chunking, offsets, conflicts and provenance are all glue code |
| P0 | Slot Filling | implemented | four blocks with per-turn rules that every conversation repeats |
| P0 | Safe Text-to-SQL | implemented | two checks with one policy, exact truncation, verifiable value |
| P0 | Structured Generation | not a recipe | `structured_output` with a dataclass and `SchemaVerifier` already is it |
| P0 | Intent Routing | not a recipe | `classify` (rules, embedding, model) plus `route` with `minimum_confidence` |
| P0 | Rule-first Decision | not a recipe | rules are business code; `classify` and `route` already go rules first |
| P0 | Controlled Tool Execution | implemented | input and output checks around a journaled call, honest unknown outcomes |
| P1 | Multi-document QA | covered | Grounded RAG over several sources |
| P1 | Entity Resolution | covered | `link_entity` with `MasterCodeVerifier` |
| P1 | Template Generation, Privacy Processing | covered | `render_template`; `mask_pii` with `PiiVerifier` |
| P1 | Batch Processing | covered | `classify_batch`, `ctx.parallel(..., limit=n)` |
| P1 | Human Approval | covered | the core approval ledger and `ext.trust.human_review` |
| P1 | Document Summarization | implemented | chunked map and ordered tree reduce with bounded concurrency |
| P1 | Document Comparison | implemented | reuses Document Extraction for both sides |
| P1 | Data Reconciliation | new block `reconcile` | deterministic and independent, so a block with a paired verifier |
| P2 | Iterative Refinement | implemented | loops on the `revise` decision and its diagnostics |
| P2 | Parallel Analysis, Multi-agent Review | not a recipe | `ctx.parallel(..., limit=n)` and `ctx.delegate`; the aggregation rule is business logic |
| P2 | Task Decomposition | not a recipe | a model-made plan has no verifiable contract yet; plain agents calling agents cover it |

## What building the recipes changed in the blocks

- `ctx.parallel(*calls, limit=n)` bounds how many calls are in flight. Document extraction
  needed it; recipes must not own semaphores.
- `EntityType(name, description, patterns=...)` keeps a field's patterns with the field, so
  extraction and slot filling describe a field once.
- `SpanInSourceVerifier(..., source_field=None)` checks spans against evidence documents by
  `evidence_id`, like `CitationVerifier`, instead of the full text inside the released value.
- `text_to_sql` tells the model the policy's tables and columns when `schema=` is not given.
- `reconcile` is a new block, and `extract.FoundBy`, `rerank.MAX_DOCUMENTS` and
  `dispatch_tool.Offered` are public so recipes never import a block's internal modules.
- `answer(prompt=None)` uses the default instruction, like the other model blocks.
- `json_value` and the core snapshot build error paths only on failure: `json_value` is about
  three times faster on large results with the same output.

## Measured cost

`scripts/bench_recipes.py` runs each recipe and a hand-written block composition doing the same
work against the same fake providers (5 ms latency, 400 RAG runs at concurrency 32).

| | Grounded RAG, blocks | Grounded RAG, recipe | Extraction, blocks | Extraction, recipe |
|---|---|---|---|---|
| lines in the agent | 9 | 3 | 28 | 3 |
| model / search calls per run | 1 / 2 | 1 / 2 | 10 / 0 | 10 / 0 |
| audit events per run | 22 | 28 | 48 | 50 |

Latency and throughput were the same within noise for Grounded RAG; the extraction recipe was
about 10 to 20 percent slower at concurrency 32 because it releases more provenance per value
(`field`, `found_by`, `confidence`). A recipe adds no model call, no second verification and no
execution layer; it adds two audit events (its own span). These numbers come from fake providers
and say nothing about answer quality.

`scripts/bench_verification_extended.py`, the capacity planning benchmark, also runs Grounded
RAG at concurrency 32 over three sources, with all of them up and with one of them down, and
reports it in the same form as its other scenarios.

## Evaluating quality

`scripts/eval_recipes.py --chat module:function` runs the recipes over labelled cases with your
model (an async prompt-to-reply function wrapped with `chat_model`) and reports citation
validity, abstention, field accuracy, missing-field detection, SQL policy compliance and result
accuracy, slot accuracy and the number of questions asked. Without `--chat` it runs an offline
reference model that only proves the harness, and says `"quality_measured": false`.
