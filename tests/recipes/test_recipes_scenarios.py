import asyncio
import sqlite3
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from block_fakes import running, scripted
from domain_blocks import keyword_search
from motif.agent.blocks import json_value
from motif.agent.blocks.calculate import CalculationVerifier, calculate
from motif.agent.blocks.clarify import Slot
from motif.agent.blocks.classify import Label, classify
from motif.agent.blocks.extract import EntityType, SpanInSourceVerifier
from motif.agent.blocks.generate import CitationVerifier
from motif.agent.blocks.guardrail import guardrail, length_check
from motif.agent.blocks.mask_pii import PiiVerifier, mask_pii
from motif.agent.blocks.parse_document import ParseRequest, ParserProvider, parse_document
from motif.agent.blocks.render_template import render_template
from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery
from motif.agent.blocks.route import route
from motif.agent.blocks.text_to_sql import SqlPolicy, SqlPolicyVerifier
from motif.agent.blocks.track_state import DialogueState
from motif.agent.recipes.document_extraction import extract_document
from motif.agent.recipes.grounded_rag import answer_from_sources
from motif.agent.recipes.safe_sql import ask_database
from motif.agent.recipes.slot_filling import fill_slots
from motif.agent.sdk import (
    Context,
    NodeKind,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    agent,
    node_spec_of,
)
from motif.packs import kr
from recipe_fakes import FAQ, quoting_model

PHONE = EntityType("phone", patterns=(r"01\d-\d{3,4}-\d{4}",))
INTENTS = (Label("booking", "book a visit"), Label("question", "ask about a policy"))
INTENT_RULES = {"booking": (r"\bbook\b", r"예약"), "question": (r"\?$",)}


async def test_support_agent_answers_questions_and_books_visits_without_leaking_pii() -> None:
    index = keyword_search("faq", FAQ)
    writer = quoting_model()

    @agent(requires=["reply.cited", "reply.no_pii"])
    async def answer_question(ctx: Context, text: str) -> ReleaseResult:
        found = await answer_from_sources(ctx, text, [index], model=writer)
        return await ctx.release(found.value, evidence=found.evidence)

    @agent(requires=["reply.no_pii"])
    async def book_visit(ctx: Context, text: str, state: DialogueState) -> ReleaseResult:
        turn = await fill_slots(
            ctx, text, state, fields=[PHONE], required=[Slot("phone", "Which number?")]
        )
        if not turn.complete:
            return await ctx.release({"reply": turn.questions[0]})
        reply = await render_template(ctx, "Booked. We will call ${phone}.", turn.slots)
        checked = await guardrail(ctx, reply, [length_check(maximum=200)], stage="output")
        assert checked.allowed
        masked = await mask_pii(ctx, reply, patterns=kr.patterns.PATTERNS)
        return await ctx.release({"reply": masked.text})

    @agent(calls_agents=[answer_question, book_visit])
    async def support(ctx: Context, message: str, state: DialogueState) -> ReleaseResult:
        masked = await mask_pii(ctx, message, patterns=kr.patterns.PATTERNS)
        intent = await classify(ctx, masked.text, INTENTS, rules=INTENT_RULES)
        routed = await route(
            ctx, intent, {"booking": "book", "question": "answer"}, fallback="answer"
        )
        if routed.destination == "book":
            return await book_visit(ctx, message, state)
        return await answer_question(ctx, masked.text)

    runtime = Runtime.development(
        providers=[index, writer],
        agents=[support, answer_question, book_visit],
        verifiers=[
            CitationVerifier("reply.cited"),
            PiiVerifier("reply.no_pii", patterns=kr.patterns.PATTERNS),
        ],
    )
    async with runtime.run("question") as ctx:
        answered = await support(ctx, "Can unused items be refunded?", DialogueState({}))
    async with runtime.run("booking-1") as ctx:
        asked = await support(ctx, "I want to book a visit", DialogueState({}))
    async with runtime.run("booking-2") as ctx:
        booked = await support(ctx, "book it, 010-1234-5678", DialogueState({}))
    assert answered.decision is ReleaseDecision.RELEASE
    assert answered.value["claims"][0]["citations"][0]["evidence_id"] == "refund"
    assert asked.value == {"reply": "Which number?"}
    assert booked.decision is ReleaseDecision.RELEASE
    assert booked.value == {"reply": "Booked. We will call [mobile_phone]."}


INVOICE_PAGES = [
    "Invoice INV-0042\nItem A 1,200.00 USD\nItem B 300.50 USD",
    "Item C 99.50 USD\nPlease pay by 2026-12-31.",
]


async def pages(request: ParseRequest) -> Mapping[str, Any]:
    return {"pages": [{"number": n, "text": t} for n, t in enumerate(INVOICE_PAGES, start=1)]}


async def test_invoice_agent_extracts_amounts_from_pages_and_proves_the_total() -> None:
    parser = ParserProvider("parser", pages)
    amount = EntityType("amount", patterns=(r"\d[\d,]*\.\d{2}(?= USD)",))
    invoice = EntityType("invoice", patterns=(r"INV-\d{4}",))

    @agent(requires=["invoice.in_source", "invoice.math"])
    async def read_invoice(ctx: Context, pdf: bytes) -> ReleaseResult:
        parsed = await parse_document(ctx, pdf, provider=parser)
        fields = await extract_document(
            ctx, parsed, [invoice, amount], multiple=["amount"], document_id="inv"
        )
        amounts = {
            f"a{n}": found.text.replace(",", "")
            for n, found in enumerate(fields.found)
            if found.field == "amount"
        }
        expression = " + ".join(amounts)
        total = await calculate(ctx, expression, amounts)
        value = {
            **fields.value,
            "calculation": {"expression": expression, "variables": amounts, "result": str(total)},
        }
        return await ctx.release(value, evidence=fields.evidence)

    runtime = Runtime.development(
        providers=[parser],
        agents=[read_invoice],
        verifiers=[
            SpanInSourceVerifier("invoice.in_source", source_field=None),
            CalculationVerifier("invoice.math"),
        ],
    )
    async with runtime.run("invoice") as ctx:
        result = await read_invoice(ctx, b"%PDF-1.7")
    assert result.decision is ReleaseDecision.RELEASE
    assert Decimal(result.value["calculation"]["result"]) == Decimal("1600.00")
    assert result.value["values"]["invoice"] == ["INV-0042"]
    assert {entity["evidence_id"] for entity in result.value["entities"]} == {
        "inv#page-1",
        "inv#page-2",
    }


POLICY = SqlPolicy(
    frozenset({"orders"}),
    dialect="sqlite",
    columns={"orders": frozenset({"total", "status"})},
    maximum_limit=100,
)


async def test_report_agent_turns_a_question_into_checked_sql_and_an_exact_sum() -> None:
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        "CREATE TABLE orders (total TEXT, status TEXT);"
        "INSERT INTO orders VALUES ('19.99', 'paid'), ('5.01', 'paid'), ('100', 'refunded');"
    )

    async def query(sql: SqlQuery) -> Mapping[str, Any]:
        cursor = connection.execute(sql.sql)
        return {
            "columns": [c[0] for c in cursor.description],
            "rows": [list(r) for r in cursor.fetchmany(sql.maximum_rows)],
        }

    warehouse = SqlProvider("warehouse", query)
    writer = scripted({"sql": "SELECT total FROM orders WHERE status = 'paid' LIMIT 100"})

    @agent(requires=["report.sql", "report.math"])
    async def report(ctx: Context, question: str) -> ReleaseResult:
        found = await ask_database(
            ctx, question, model=writer.provider, source=warehouse, policy=POLICY
        )
        variables = {f"t{n}": row[0] for n, row in enumerate(found.rows.rows)}
        expression = " + ".join(variables)
        total = await calculate(ctx, expression, variables)
        text = await render_template(ctx, "Paid total: ${total}", {"total": total})
        calculation = {"expression": expression, "variables": variables, "result": total}
        return await ctx.release(
            json_value({**found.value, "calculation": calculation, "text": text})
        )

    runtime = Runtime.development(
        providers=[writer.provider, warehouse],
        agents=[report],
        verifiers=[SqlPolicyVerifier("report.sql", POLICY), CalculationVerifier("report.math")],
    )
    try:
        async with runtime.run("report") as ctx:
            result = await report(ctx, "total of paid orders")
    finally:
        connection.close()
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value["text"] == "Paid total: 25.00"


async def test_many_questions_over_many_sources_run_bounded_in_one_run_and_across_runs() -> None:
    sources = [keyword_search(f"shard-{n}", FAQ[n:] + FAQ[:n]) for n in range(3)]
    writer = quoting_model()
    questions = ["refunded?", "ship?", "exchanged?"] * 4
    async with running(writer, *sources) as ctx:
        answers = await ctx.parallel(
            *(answer_from_sources(ctx, q, sources, model=writer) for q in questions), limit=4
        )
    assert [answer.cited[0].id for answer in answers[:3]] == ["refund", "shipping", "exchange"]

    runtime = Runtime.development(providers=[writer, *sources])

    async def one_run(number: int) -> str | None:
        async with runtime.run(f"run-{number}") as run_ctx:
            found = await answer_from_sources(run_ctx, questions[number], sources, model=writer)
            return found.cited[0].id

    cited = await asyncio.gather(*(one_run(n) for n in range(12)))
    assert cited == [["refund", "shipping", "exchange"][n % 3] for n in range(12)]


def test_recipes_are_blocks_with_a_role_so_traces_and_the_viewer_show_them() -> None:
    from motif.agent.recipes import (
        document_extraction,
        grounded_rag,
        hybrid_search,
        safe_sql,
        slot_filling,
    )

    recipes = {
        hybrid_search.hybrid_search: "hybrid_search",
        grounded_rag.answer_from_documents: "grounded_answer",
        grounded_rag.answer_from_sources: "grounded_rag",
        document_extraction.extract_document: "document_extraction",
        slot_filling.fill_slots: "slot_filling",
        safe_sql.ask_database: "safe_sql",
    }
    for recipe, role in recipes.items():
        spec = node_spec_of(recipe)
        assert spec is not None and spec.kind is NodeKind.BLOCK and spec.role == role
