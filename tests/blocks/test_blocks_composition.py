import asyncio
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from block_fakes import EventLog, running, scripted
from domain_blocks import (
    DOMAIN_BLOCKS,
    ChunkProvenanceVerifier,
    keyword_search,
    order_number_check,
    triage,
)
from motif.agent.blocks import date as dates
from motif.agent.blocks import json_value
from motif.agent.blocks.answer import answer
from motif.agent.blocks.calculate import CalculationVerifier, calculate
from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.clarify import Slot, clarify
from motif.agent.blocks.date import DateVerifier
from motif.agent.blocks.extract import EntityType, SpanInSourceVerifier, extract
from motif.agent.blocks.generate import CitationVerifier, generate
from motif.agent.blocks.guardrail import guardrail, length_check
from motif.agent.blocks.merge_ranked import merge_ranked
from motif.agent.blocks.pack_context import pack_context
from motif.agent.blocks.parse_document import ParseRequest, ParserProvider, parse_document
from motif.agent.blocks.pii import PiiVerifier
from motif.agent.blocks.query_sql import query_sql
from motif.agent.blocks.render_template import render_template
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.blocks.repository.search import Document, SearchProvider
from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery
from motif.agent.blocks.rerank import cross_encoder_provider, rerank
from motif.agent.blocks.retrieve import retrieve
from motif.agent.blocks.text_to_sql import SqlPolicy, SqlPolicyVerifier, text_to_sql
from motif.agent.blocks.track_state import DialogueState, track_state
from motif.agent.sdk import NodeKind, ReleaseDecision, Runtime, Verdict, agent, node_spec_of
from motif.packs import ko, kr

PAGES = [
    "환불 규정\n\n결제 후 7일 이내에는 전액 환불됩니다. 7일이 지나면 수수료 10%를 뺍니다.",
    "교환 규정\n\n교환은 고객센터로 문의하세요. 배송비는 고객이 부담합니다.",
]


async def parse_pages(request: ParseRequest) -> Mapping[str, Any]:
    return {"pages": [{"number": n, "text": text} for n, text in enumerate(PAGES, start=1)]}


class Overlap:
    def predict(self, pairs: list[tuple[str, str]], /) -> list[float]:
        return [float(len(set(query.split()) & set(text.split()))) for query, text in pairs]


def answering_from(documents_seen: list[list[str]]) -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        shown = request.input["documents"]
        documents_seen.append([document["id"] for document in shown])
        refund = next(document for document in shown if "전액 환불" in document["text"])
        return {
            "text": "결제 후 7일 이내에는 전액 환불됩니다.",
            "claims": [
                {
                    "text": "7일 이내 전액 환불",
                    "citations": [
                        {"evidence_id": refund["id"], "quote": "결제 후 7일 이내에는 전액 환불"}
                    ],
                }
            ],
        }

    return ModelProvider("writer", complete)


async def ingested(parser: ParserProvider) -> tuple[Document, ...]:
    async with running(parser) as ctx:
        parsed = await parse_document(ctx, b"%PDF-1.7", provider=parser)
        return await chunk(ctx, parsed, size=40, overlap=10, document_id="policy")


async def test_document_question_answering_keeps_sources_from_page_to_release() -> None:
    parser = ParserProvider("parser", parse_pages)
    index = keyword_search("index", await ingested(parser))
    seen: list[list[str]] = []
    writer = answering_from(seen)
    reranker = cross_encoder_provider("reranker", Overlap())

    @agent(requires=["answer.cited"])
    async def ask_policy(ctx: Any, question: str) -> Any:
        by_words = await retrieve(ctx, question, source=index, limit=4)
        by_topic = await retrieve(ctx, "환불 규정", source=index, limit=4)
        fused = await merge_ranked(ctx, [by_words, by_topic], weights=[0.7, 0.3])
        ranked = await rerank(ctx, question, fused, provider=reranker, limit=3)
        context = await pack_context(ctx, ranked, budget=120)
        found = await answer(ctx, writer, question, context.documents)
        released = json_value(found)
        await ctx.verify("answer.cited", released, [json_value(context.documents)])
        return found, context, await ctx.release(released)

    runtime = Runtime.development(
        providers=[index, writer, reranker],
        agents=[ask_policy],
        verifiers=[CitationVerifier("answer.cited")],
    )
    async with runtime.run("rag") as ctx:
        found, context, release = await ask_policy(ctx, "7일 이내 환불 되나요?")
    assert release.decision is ReleaseDecision.RELEASE
    cited = {document.id: document for document in context.documents}[found.cited_ids[0]]
    assert cited.metadata["page"] == 1 and cited.metadata["parent_id"] == "policy"
    start, end = cited.metadata["start"], cited.metadata["end"]
    assert PAGES[0][start:end] == cited.text
    assert context.used <= 120 and seen == [[document.id for document in context.documents]]


async def test_chunk_provenance_is_checked_by_a_custom_verifier() -> None:
    text = PAGES[0]
    runtime = Runtime.development(
        verifiers=[ChunkProvenanceVerifier("chunks.exact")], require=["chunks.exact"]
    )
    async with runtime.run("provenance") as ctx:
        pieces = await chunk(ctx, text, size=30, overlap=5, document_id="p")
        honest = json_value(pieces)
        forged = [{**honest[0], "text": "결제 후 30일 이내 전액 환불"}, *honest[1:]]
        assert await ctx.verify("chunks.exact", honest, [text]) is Verdict.PASS
        assert await ctx.verify("chunks.exact", forged, [text]) is Verdict.FAIL
        assert await ctx.verify("chunks.exact", honest) is Verdict.UNKNOWN


SUPPORT_TEMPLATE = "${name}님, ${date}까지 ${desk}에서 연락드리겠습니다."


async def test_multi_turn_support_triages_tracks_state_and_guards_the_reply() -> None:
    intent = scripted({"label": None}, name="intent")
    ner = scripted({"entities": [{"type": "name", "text": "김민수"}]}, {"entities": []}, name="ner")
    log = EventLog()
    turns = ["안녕하세요 김민수입니다 🙂 010-1234-5678", "택배가 아직 안 왔어요, ORD-123456 건이요"]
    required = [Slot("name", "성함을 알려 주세요"), Slot("desk", "어떤 문의인가요?")]
    state = DialogueState({})
    asked: list[tuple[str, ...]] = []
    async with running(intent.provider, ner.provider, log=log) as ctx:
        for message in turns:
            triaged = await triage(ctx, message, model=intent.provider)
            assert "010-1234-5678" not in triaged.masked.text
            assert "ORD-123456" not in triaged.masked.text
            names = await extract(
                ctx, triaged.masked.text, [EntityType("name")], model=ner.provider
            )
            name = names.first("name")
            updates: dict[str, Any] = {"name": None if name is None else name.text}
            if triaged.classification.label is not None:
                updates["desk"] = triaged.routing.destination
            state = await track_state(ctx, state, updates, known=["name", "desk"])
            asked.append((await clarify(ctx, required, state.slots)).missing)
        due = await dates.resolve(ctx, "내일", today=date(2026, 11, 30), rules=ko.date.resolve)
        reply = await render_template(
            ctx,
            SUPPORT_TEMPLATE,
            {**state.slots, "date": json_value(due)["date"]},
        )
        checked = await guardrail(
            ctx, reply, [length_check(maximum=200), order_number_check()], stage="output"
        )
    assert asked == [("desk",), ()]
    assert state.turn == 2 and state.slots["desk"] == "logistics_desk"
    assert reply == "김민수님, 2026-12-01까지 logistics_desk에서 연락드리겠습니다."
    assert checked.allowed
    assert intent.calls == 1
    assert any(annotation.get("route_reason") == "label" for annotation in log.block_annotations())
    assert node_spec_of(DOMAIN_BLOCKS[0]) is not None
    assert node_spec_of(DOMAIN_BLOCKS[0]).kind is NodeKind.BLOCK  # type: ignore[union-attr]


async def test_released_support_reply_passes_pii_span_and_date_verifiers() -> None:
    ner = scripted({"entities": [{"type": "city", "text": "부산"}]}, name="ner")

    @agent(requires=["reply.no_pii", "reply.spans", "reply.date"])
    async def reply(ctx: Any, message: str) -> Any:
        triaged = await triage(ctx, message)
        found = await extract(ctx, triaged.masked.text, [EntityType("city")], model=ner.provider)
        due = await dates.resolve(
            ctx, "다음 주 월요일", today=date(2026, 11, 30), rules=ko.date.resolve
        )
        return await ctx.release(
            {
                "text": triaged.masked.text,
                **json_value(found),
                **json_value(due),
                "desk": triaged.routing.destination,
            }
        )

    runtime = Runtime.development(
        providers=[ner.provider],
        agents=[reply],
        verifiers=[
            PiiVerifier("reply.no_pii", patterns=kr.patterns.PATTERNS),
            SpanInSourceVerifier("reply.spans"),
            DateVerifier("reply.date", earliest=date(2026, 11, 30)),
        ],
    )
    async with runtime.run("reply") as ctx:
        result = await reply(ctx, "부산으로 배송 문의 hong@example.com 02-123-4567")
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value["date"] == "2026-12-07"
    assert result.value["desk"] == "logistics_desk"


POLICY = SqlPolicy(
    frozenset({"orders"}),
    dialect="sqlite",
    columns={"orders": frozenset({"id", "total", "status"})},
    maximum_limit=100,
)


class Warehouse:
    def __init__(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.executescript(
            "CREATE TABLE orders (id INTEGER, total TEXT, status TEXT);"
            "INSERT INTO orders VALUES (1, '19.99', 'paid'), (2, '5.01', 'paid'),"
            "(3, '100', 'refunded');"
        )

    async def query(self, query: SqlQuery) -> Mapping[str, Any]:
        cursor = self.connection.execute(query.sql, dict(query.parameters))
        columns = [column[0] for column in cursor.description]
        return {
            "columns": columns,
            "rows": [list(row) for row in cursor.fetchmany(query.maximum_rows)],
        }


async def test_question_to_sql_to_exact_sum_is_released_with_policy_and_math_checked() -> None:
    sql = "SELECT total FROM orders WHERE status = 'paid' LIMIT 100"
    writer = scripted({"sql": "SELECT password FROM users LIMIT 1"}, {"sql": sql}, name="sql")
    database = Warehouse()
    warehouse = SqlProvider("warehouse", database.query)

    @agent(requires=["report.sql", "report.math"])
    async def report(ctx: Any) -> Any:
        written = await text_to_sql(
            ctx, "결제된 주문 합계", model=writer.provider, prompt="SQL", policy=POLICY, attempts=2
        )
        rows = await query_sql(ctx, written, source=warehouse, policy=POLICY)
        names = [f"t{index}" for index in range(len(rows.rows))]
        variables = {name: row[0] for name, row in zip(names, rows.rows, strict=True)}
        expression = " + ".join(names)
        total = await calculate(ctx, expression, variables)
        calculation = {"expression": expression, "variables": variables, "result": total}
        return await ctx.release(json_value({"sql": written, "calculation": calculation}))

    runtime = Runtime.development(
        providers=[writer.provider, warehouse],
        agents=[report],
        verifiers=[SqlPolicyVerifier("report.sql", POLICY), CalculationVerifier("report.math")],
    )
    try:
        async with runtime.run("report") as ctx:
            result = await report(ctx)
    finally:
        database.connection.close()
    assert result.decision is ReleaseDecision.RELEASE
    assert Decimal(result.value["calculation"]["result"]) == Decimal("25.00")
    assert writer.calls == 2


async def test_a_failing_provider_stops_the_pipeline_without_a_partial_answer() -> None:
    async def flaky(request: ModelRequest) -> Mapping[str, Any]:
        raise TimeoutError("upstream model timed out")

    writer = ModelProvider("writer", flaky)
    log = EventLog()
    documents = (Document("d1", "환불은 결제 후 7일 이내에 가능합니다."),)
    async with running(writer, log=log) as ctx:
        with pytest.raises(TimeoutError, match="upstream model timed out"):
            await answer(ctx, writer, "환불?", documents, attempts=3)
    failed = [event for event in log.events if event.event_type.value == "operation.failed"]
    assert len(failed) == 1


async def test_a_cancelled_model_call_leaves_the_run_usable() -> None:
    started = asyncio.Event()

    async def slow(request: ModelRequest) -> Mapping[str, Any]:
        started.set()
        await asyncio.sleep(10)
        return {"text": None}

    writer = ModelProvider("writer", slow)
    quick = scripted({"text": "ok"}, name="quick")
    documents = (Document("d1", "환불은 결제 후 7일 이내에 가능합니다."),)
    async with running(writer, quick.provider) as ctx:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(answer(ctx, writer, "환불?", documents), timeout=0.05)
        assert started.is_set()
        assert await generate(ctx, quick.provider, "p", "x") == "ok"


async def test_blocks_run_concurrently_in_one_run_and_across_runs() -> None:
    in_flight = 0
    peak = 0

    async def search(request: Any) -> Mapping[str, Any]:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return {"documents": [{"id": request.query, "text": request.query}]}

    source = SearchProvider("index", search)
    runtime = Runtime.development(providers=[source])
    async with runtime.run("parallel") as ctx:
        queries = [f"q{n}" for n in range(20)]
        found = await ctx.parallel(*(retrieve(ctx, query, source=source) for query in queries))
    assert [documents[0].id for documents in found] == queries

    async def one_run(number: int) -> Sequence[Document]:
        async with runtime.run(f"run-{number}") as run_ctx:
            return await retrieve(run_ctx, f"r{number}", source=source)

    results = await asyncio.gather(*(one_run(number) for number in range(30)))
    assert [documents[0].id for documents in results] == [f"r{n}" for n in range(30)]
    assert peak > 1
