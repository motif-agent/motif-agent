import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

import pytest

from block_fakes import FakeCalls, running, verified
from motif.agent.blocks.answer import answer
from motif.agent.blocks.assurance import InjectionVerifier
from motif.agent.blocks.calculate import calculate
from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.clarify import Slot, clarify
from motif.agent.blocks.classify import (
    Classification,
    ClassificationInvalid,
    classify,
    classify_batch,
)
from motif.agent.blocks.dispatch_tool import dispatch_tool
from motif.agent.blocks.extract import extract
from motif.agent.blocks.generate import GroundingVerifier, generate
from motif.agent.blocks.guardrail import guardrail, length_check, model_check
from motif.agent.blocks.link_entity import link_entity
from motif.agent.blocks.mask_pii import mask_pii
from motif.agent.blocks.merge_ranked import merge_ranked
from motif.agent.blocks.normalize import normalize
from motif.agent.blocks.pack_context import pack_context
from motif.agent.blocks.parse_document import ParserProvider, parse_document
from motif.agent.blocks.query_sql import query_sql
from motif.agent.blocks.render_template import render_template
from motif.agent.blocks.repository.master import MasterProvider, MasterQuery, MasterRecord
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    chat_model,
    chat_prompt,
    reply_object,
)
from motif.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from motif.agent.blocks.repository.sql import Rows, SqlProvider, SqlQuery
from motif.agent.blocks.rerank import cross_encoder_provider, rerank
from motif.agent.blocks.resolve_date import resolve_date
from motif.agent.blocks.retrieve import retrieve
from motif.agent.blocks.route import route
from motif.agent.blocks.structured_output import SchemaVerifier, structured_output
from motif.agent.blocks.structured_output.typed import schema_of
from motif.agent.blocks.text_to_sql import SqlPolicy, text_to_sql
from motif.agent.blocks.track_state import DialogueState, track_state
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.sdk import Verdict, block

type Chat = Callable[[str], Awaitable[str]]


def replying(*replies: str) -> tuple[Chat, list[str]]:
    prompts: list[str] = []

    async def chat(prompt: str) -> str:
        prompts.append(prompt)
        return replies[min(len(prompts), len(replies)) - 1]

    return chat, prompts


async def search(request: SearchRequest) -> list[Document]:
    return [Document("faq-1", "환불은 결제 후 7일 이내에 가능합니다.", 0.9)]


async def lookup(query: MasterQuery) -> list[MasterRecord]:
    return [MasterRecord("D001", "Tylenol", 0.9)]


async def warehouse(query: SqlQuery) -> Rows:
    return Rows(("id",), ((1,),))


async def pages(request: Any) -> Mapping[str, Any]:
    return {"pages": [{"number": 1, "text": "환불 규정"}]}


class Overlap:
    def predict(self, pairs: list[tuple[str, str]], /) -> list[float]:
        return [1.0 for _ in pairs]


@block
async def refund_tool(ctx: Any, order_id: str) -> str:
    return f"refunded {order_id}"


POLICY = SqlPolicy(frozenset({"orders"}), dialect="sqlite", maximum_limit=100)


async def test_every_block_has_a_basic_use_without_internal_knowledge() -> None:
    llm = chat_model("llm", replying('{"label": "refund", "confidence": 0.9}')[0])
    writer = chat_model("writer", replying('```json\n{"text": "7일 이내 가능합니다."}\n```')[0])
    sql = chat_model("sql", replying('{"sql": "SELECT id FROM orders LIMIT 10"}')[0])
    cited = chat_model(
        "cited",
        replying(
            json.dumps(
                {
                    "text": "7일 이내 환불됩니다.",
                    "claims": [
                        {
                            "text": "7일",
                            "citations": [{"evidence_id": "faq-1", "quote": "결제 후 7일 이내에"}],
                        }
                    ],
                }
            )
        )[0],
    )
    batch = chat_model("batch", replying('{"results": [{"label": "refund"}, {"label": null}]}')[0])
    index = SearchProvider("index", search)
    master = MasterProvider("master", lookup)
    source = SqlProvider("warehouse", warehouse)
    parser = ParserProvider("parser", pages)
    reranker = cross_encoder_provider("reranker", Overlap())
    providers = (llm, batch, writer, sql, cited, index, master, source, parser, reranker)
    async with running(*providers) as ctx:
        documents = await retrieve(ctx, "환불", source=index)
        assert documents[0].id == "faq-1"
        assert (
            await classify(ctx, "환불해 주세요", ["refund", "delivery"], model=llm)
        ).label == "refund"
        batched = await classify_batch(ctx, ["a", "b"], ["refund"], model=batch)
        assert [result.label for result in batched] == ["refund", None]
        assert (await extract(ctx, "A-123 주문", ["order"], patterns={"order": [r"A-\d+"]})).first(
            "order"
        )
        assert await generate(ctx, writer, "FAQ로 답하라", "환불 되나요?") == "7일 이내 가능합니다."
        assert (await answer(ctx, cited, "환불?", documents)).cited_ids == ("faq-1",)
        assert await calculate(ctx, "price * 3", {"price": "1.10"}) == Decimal("3.30")
        assert (await chunk(ctx, "긴 문서 본문", document_id="doc"))[0].id == "doc#1"
        assert (await pack_context(ctx, documents, budget=100)).documents == documents
        assert (await merge_ranked(ctx, [documents, documents]))[0].id == "faq-1"
        assert (await rerank(ctx, "환불", documents, provider=reranker, limit=1))[0].score == 1.0
        assert (await mask_pii(ctx, "kim@example.com")).text == "[email]"
        assert await normalize(ctx, " a　 b ") == "a b"
        assert await render_template(ctx, "${name}님", {"name": "김"}) == "김님"
        resolved = await resolve_date(ctx, "2026-01-02", today=date(2026, 1, 1))
        assert resolved.value == date(2026, 1, 2)
        assert (await clarify(ctx, [Slot("order", "주문 번호는요?")], {})).questions
        assert (await track_state(ctx, DialogueState({}), {"order": "A-1"})).slots == {
            "order": "A-1"
        }
        routed = await route(
            ctx, Classification((), "rules"), {"refund": "billing"}, fallback="human"
        )
        assert routed.destination == "human"
        assert (await guardrail(ctx, "안녕", [length_check(maximum=10)], stage="input")).allowed
        assert (await link_entity(ctx, "타이레놀", "drug", master=master)).code == "D001"
        assert (await parse_document(ctx, b"%PDF", provider=parser)).pages[0].text == "환불 규정"
        assert await dispatch_tool(ctx, {"refund": refund_tool}, "refund", "e-1", {"order_id": "1"})
        written = await text_to_sql(ctx, "주문 id", model=sql, policy=POLICY)
        assert (await query_sql(ctx, written, source=source, policy=POLICY)).rows == ((1,),)


@dataclass(frozen=True)
class Item:
    name: str
    quantity: int = 1


class Currency(Enum):
    KRW = "KRW"
    USD = "USD"


@dataclass(frozen=True)
class Invoice:
    number: str
    issued: date
    total: Decimal
    currency: Currency
    status: Literal["paid", "unpaid"]
    items: list[Item]
    memo: str | None = None
    tags: dict[str, str] = field(default_factory=dict)


INVOICE = {
    "number": "INV-1",
    "issued": "2026-11-30",
    "total": "12.50",
    "currency": "KRW",
    "status": "paid",
    "items": [{"name": "pen", "quantity": 2}, {"name": "ink"}],
}


async def test_structured_output_takes_a_dataclass_as_the_whole_contract() -> None:
    chat, prompts = replying("Here it is: " + json.dumps(INVOICE) + " Done.")
    llm = chat_model("llm", chat)
    async with running(llm) as ctx:
        invoice = await structured_output(ctx, llm, "청구서 본문", Invoice)
    assert invoice == Invoice(
        "INV-1",
        date(2026, 11, 30),
        Decimal("12.50"),
        Currency.KRW,
        "paid",
        [Item("pen", 2), Item("ink")],
    )
    assert "청구서 본문" in prompts[0] and "JSON Schema" in prompts[0] and '"issued"' in prompts[0]
    schema = schema_of(Invoice)
    assert schema["required"] == ["number", "issued", "total", "currency", "status", "items"]
    assert schema["properties"]["status"] == {"enum": ["paid", "unpaid"]}
    assert schema["properties"]["memo"] == {"anyOf": [{"type": "string"}, {"type": "null"}]}
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ({**INVOICE, "items": [{"quantity": 1}]}, r"response.items\[0\]: is missing name"),
        ({**INVOICE, "status": "late"}, "response.status: must be one of 'paid', 'unpaid'"),
        ({**INVOICE, "issued": "30/11/2026"}, "response.issued: must be a date"),
        ({**INVOICE, "total": "lots"}, "response.total: must be a decimal number"),
        ({**INVOICE, "extra": 1}, "response: has unknown fields extra"),
        ({**INVOICE, "items": [{"name": "pen", "quantity": True}]}, "must be an integer"),
    ],
)
async def test_structured_output_names_the_field_a_model_got_wrong(bad: Any, message: str) -> None:
    llm = chat_model("llm", replying(json.dumps(bad))[0])
    async with running(llm) as ctx:
        with pytest.raises(Exception, match=message):
            await structured_output(ctx, llm, "본문", Invoice)
    assert (await verified(SchemaVerifier("invoice", Invoice), bad)).verdict is Verdict.FAIL
    assert (await verified(SchemaVerifier("invoice", Invoice), INVOICE)).verdict is Verdict.PASS


@dataclass
class Loop:
    next: "Loop | None"


def test_unsupported_types_are_refused_before_any_model_call() -> None:
    @dataclass
    class Opaque:
        value: object

    with pytest.raises(TypeError, match="is not supported"):
        schema_of(Opaque)
    with pytest.raises(TypeError, match="refers to itself"):
        schema_of(Loop)
    with pytest.raises(ValueError, match="parse: must be a dataclass or a function"):
        SchemaVerifier("x", 3)  # type: ignore[arg-type]


def test_chat_prompt_shows_the_task_the_input_the_settings_and_the_schema() -> None:
    request = ModelRequest(
        "Classify.", "환불", {"labels": ["refund"], "task": "x"}, {"type": "object"}
    )
    prompt = chat_prompt(request)
    assert prompt.startswith('Classify.\n\nInput:\n"환불"')
    assert '"labels": [\n    "refund"' in prompt and '"task"' not in prompt
    assert prompt.endswith('It must match this JSON Schema:\n{\n  "type": "object"\n}')


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ('{"label": "a"}', {"label": "a"}),
        ('```json\n{"label": "a"}\n```', {"label": "a"}),
        ('Sure {not json} then {"label": {"x": 1}} bye', {"label": {"x": 1}}),
        ("no json at all", {"unparsed_reply": "no json at all"}),
        ('["a"]', {"unparsed_reply": '["a"]'}),
    ],
)
def test_reply_object_finds_the_json_object_in_a_chat_reply(reply: str, expected: Any) -> None:
    assert reply_object(reply) == expected


async def test_an_unparsable_chat_reply_is_retried_then_reported() -> None:
    chat, prompts = replying("I think it is refund.", '{"label": "refund"}')
    llm = chat_model("llm", chat)
    stubborn = chat_model("stubborn", replying("refund")[0])
    async with running(llm, stubborn) as ctx:
        assert (await classify(ctx, "x", ["refund"], model=llm, attempts=2)).label == "refund"
        with pytest.raises(ClassificationInvalid, match="response has no 'label' field"):
            await classify(ctx, "x", ["refund"], model=stubborn)
    assert len(prompts) == 2


async def test_chat_model_refuses_embedding_requests_and_non_text_replies() -> None:
    async def number(prompt: str) -> str:
        return 3  # type: ignore[return-value]

    with pytest.raises(ValueError, match="cannot answer embedding requests"):
        await chat_model("llm", replying("{}")[0]).probe(ModelRequest("", ["t"], {"task": "embed"}))
    pdf = ModelRequest("", {"data_base64": "JVBERg=="}, {"task": "parse_document"})
    with pytest.raises(ValueError, match="cannot read document bytes as text"):
        await chat_model("llm", replying("{}")[0]).probe(pdf)
    with pytest.raises(ModelResponseInvalid, match="chat: must return a string"):
        await chat_model("llm", number).probe(ModelRequest("i", "x"))


class Recording:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> Mapping[str, Any]:
        self.requests.append(request)
        return dict(self.response)


DOCS = (Document("a", "환불은 결제 후 7일 이내에 가능합니다."), Document("b", "교환 문의"))
CASES: list[tuple[str, Any, Callable[[Any, ModelProvider], Awaitable[Any]]]] = [
    (
        "classify",
        {"label": "refund", "confidence": 0.5},
        lambda c, m: classify(c, "x", ["refund"], model=m),
    ),
    (
        "classify_multiple",
        {"labels": ["refund"]},
        lambda c, m: classify(c, "x", ["refund", "b"], model=m, multiple=True),
    ),
    (
        "classify_batch",
        {"results": [{"label": "refund"}, {"label": None}]},
        lambda c, m: classify_batch(c, ["x", "y"], ["refund"], model=m),
    ),
    (
        "extract",
        {"entities": [{"type": "city", "text": "서울", "start": 0, "end": 2}]},
        lambda c, m: extract(c, "서울", ["city"], model=m),
    ),
    ("generate", {"text": "hi"}, lambda c, m: generate(c, m, "say hi", None, maximum_length=10)),
    (
        "resolve_date",
        {"date": "2026-12-25"},
        lambda c, m: resolve_date(c, "크리스마스", today=date(2026, 1, 1), model=m),
    ),
    (
        "route",
        {"destination": "billing"},
        lambda c, m: route(
            c, Classification((), "rules"), {"r": "billing"}, fallback="human", model=m, text="t"
        ),
    ),
    (
        "text_to_sql",
        {"sql": "SELECT id FROM orders LIMIT 1"},
        lambda c, m: text_to_sql(c, "q", model=m, policy=POLICY),
    ),
    (
        "guardrail",
        {"decision": "allow", "reason_code": "ok"},
        lambda c, m: guardrail(c, "x", [model_check("judge", m)], stage="input"),
    ),
    (
        "answer",
        {
            "text": "t",
            "claims": [
                {"text": "c", "citations": [{"evidence_id": "a", "quote": "결제 후 7일 이내에"}]}
            ],
        },
        lambda c, m: answer(c, m, "q", DOCS),
    ),
    ("rerank", {"scores": {"a": 1.0, "b": 2.0}}, lambda c, m: rerank(c, "q", DOCS, provider=m)),
    (
        "parse_document",
        {"pages": [{"number": 1, "text": "p"}]},
        lambda c, m: parse_document(c, b"%PDF", provider=m),
    ),
    ("structured_output", INVOICE, lambda c, m: structured_output(c, m, "x", Invoice)),
]


@pytest.mark.parametrize(("name", "response", "call"), CASES, ids=[case[0] for case in CASES])
async def test_each_model_block_states_its_task_and_a_schema_its_reader_accepts(
    name: str, response: Any, call: Callable[[Any, ModelProvider], Awaitable[Any]]
) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    recording = Recording(response)
    model = ModelProvider("model", recording.complete)
    async with running(model) as ctx:
        await call(ctx, model)
    sent = recording.requests[0]
    assert sent.instruction.strip()
    assert sent.response_schema is not None
    jsonschema.Draft202012Validator.check_schema(sent.response_schema)
    jsonschema.validate(response, sent.response_schema)


@pytest.mark.parametrize(
    ("verifier", "judgement"),
    [
        (
            GroundingVerifier("g", ModelProvider("judge", Recording({}).complete)),
            {"grounded": True},
        ),
        (
            InjectionVerifier("i", judge=ModelProvider("judge", Recording({}).complete)),
            {"injected": False},
        ),
    ],
)
async def test_model_verifiers_work_with_defaults_and_state_their_schema(
    verifier: Any, judgement: Any
) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    calls = FakeCalls(invoked=judgement)
    result = await verified(verifier, {"answer": "x"}, [{"doc": "y"}], calls)
    assert result.verdict is Verdict.PASS
    sent = calls.asked[0][3]
    assert sent["instruction"].strip()
    jsonschema.validate(judgement, sent["response_schema"])


async def test_providers_may_return_block_types_instead_of_json() -> None:
    index = SearchProvider("index", search)
    master = MasterProvider("master", lookup)
    source = SqlProvider("warehouse", warehouse)
    assert (await index.probe(SearchRequest("q", 3)))[0].score == 0.9
    assert (await master.probe(MasterQuery("drug", "t")))[0].code == "D001"
    assert await source.probe(SqlQuery("SELECT id FROM orders LIMIT 1", 5)) == Rows(
        ("id",), ((1,),)
    )


async def test_an_unregistered_provider_says_how_to_register_it() -> None:
    llm = chat_model("llm", replying("{}")[0])
    async with running() as ctx:
        with pytest.raises(MediationDenied) as denied:
            await classify(ctx, "x", ["refund"], model=llm)
    assert denied.value.reason == "unregistered_operation"
    assert "model_call 'llm.complete' has no registered adapter" in str(denied.value)
    assert "providers=[...]" in str(denied.value)


async def test_one_string_instead_of_a_list_of_labels_is_refused_clearly() -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match="labels: must be a sequence, not one string"):
            await classify(ctx, "x", "refund", rules={"refund": ["x"]})
        with pytest.raises(ValueError, match="types: must be a sequence, not one string"):
            await extract(ctx, "x", "city", patterns={"city": ["x"]})
