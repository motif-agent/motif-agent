"""Quality evaluation of the recipes against a model you choose.

Each recipe runs over a small labelled case set and the script reports what the recipe's
purpose calls for: citation validity and abstention for grounded RAG, field accuracy for
document extraction, policy compliance and result accuracy for safe text-to-SQL, and slot
accuracy and questions asked for slot filling.

Pass a real model with ``--chat module:function``, an async function that takes a prompt and
returns the model's reply text; it is wrapped with ``chat_model``. Without it the script runs an
offline reference model that only proves the harness works: the report then says
``"quality_measured": false`` and its numbers say nothing about any model.
Run with ``uv run python scripts/eval_recipes.py [--chat module:function] [--json PATH]``.
"""

import argparse
import asyncio
import importlib
import json
import re
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from motif.agent.blocks.clarify import Slot
from motif.agent.blocks.extract import EntityType
from motif.agent.blocks.generate import CitationVerifier
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, chat_model
from motif.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from motif.agent.blocks.repository.sql import SqlProvider, SqlQuery
from motif.agent.blocks.text_to_sql import SqlPolicy, violations
from motif.agent.blocks.track_state import DialogueState
from motif.agent.recipes.document_extraction import extract_document
from motif.agent.recipes.grounded_rag import answer_from_sources
from motif.agent.recipes.safe_sql import ask_database
from motif.agent.recipes.slot_filling import fill_slots
from motif.agent.sdk import Context, ReleaseDecision, ReleaseResult, Runtime, agent

WORD = re.compile(r"\w+")
CORPUS = (
    Document("refund", "Unused items can be refunded within 14 days of delivery."),
    Document("shipping", "Orders ship within 2 business days from the warehouse."),
    Document("exchange", "Items can be exchanged once within 30 days of delivery."),
    Document("warranty", "Electronics carry a one year warranty against defects."),
)
RAG_CASES = (
    ("How many days do I have to get a refund?", "refund"),
    ("How fast do orders ship?", "shipping"),
    ("Can items be exchanged?", "exchange"),
    ("How long is the warranty on electronics?", "warranty"),
    ("Do you sell gift cards?", None),
    ("What is the CEO's name?", None),
)
INVOICE_FIELDS = (
    EntityType("invoice", "invoice number"),
    EntityType("total", "amount due with currency"),
    EntityType("due", "payment due date"),
)
EXTRACTION_CASES: tuple[tuple[str, dict[str, str | None]], ...] = (
    (
        "Invoice INV-0042. Total due: 1,200.00 USD by 2026-12-31.",
        {"invoice": "INV-0042", "total": "1,200.00 USD", "due": "2026-12-31"},
    ),
    (
        "Please pay 99.50 EUR for invoice INV-7 before 2027-01-15.",
        {"invoice": "INV-7", "total": "99.50 EUR", "due": "2027-01-15"},
    ),
    (
        "Invoice INV-55 is attached. Amount: 10.00 USD.",
        {"invoice": "INV-55", "total": "10.00 USD", "due": None},
    ),
)
POLICY = SqlPolicy(
    frozenset({"orders"}),
    dialect="sqlite",
    columns={"orders": frozenset({"id", "total", "status"})},
    maximum_limit=100,
)
SQL_CASES = (
    ("How many orders are paid?", "SELECT COUNT(*) FROM orders WHERE status = 'paid'"),
    ("What is the largest order total?", "SELECT MAX(total) FROM orders"),
    ("List the ids of refunded orders.", "SELECT id FROM orders WHERE status = 'refunded'"),
)
SLOT_FIELDS = (EntityType("name", "the customer's full name"), EntityType("city", "a city"))
SLOT_REQUIRED = (Slot("name", "What is your name?"), Slot("city", "Which city?"))
SLOT_CASES: tuple[tuple[tuple[str, ...], dict[str, str | None]], ...] = (
    (("Hi, I am Kim Minsu", "I live in Busan"), {"name": "Kim Minsu", "city": "Busan"}),
    (("Lee Jiwoo from Seoul here",), {"name": "Lee Jiwoo", "city": "Seoul"}),
)

type Chat = Callable[[str], Awaitable[str]]


@dataclass
class Case:
    passed: int = 0
    total: int = 0

    def count(self, passed: bool) -> None:
        self.total += 1
        self.passed += passed

    @property
    def rate(self) -> float | None:
        return None if not self.total else round(self.passed / self.total, 3)


async def keyword_search(request: SearchRequest) -> list[Document]:
    asked = {word.casefold() for word in WORD.findall(request.query) if len(word) > 3}
    overlap = {d.id: len(asked & {w.casefold() for w in WORD.findall(d.text)}) for d in CORPUS}
    ranked = sorted((d for d in CORPUS if overlap[d.id]), key=lambda d: -overlap[d.id])
    return ranked[: request.limit]


def offline_reference() -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        if request.parameters.get("task") == "answer":
            documents = request.input["documents"]
            if not documents:
                return {"text": None, "claims": []}
            first = documents[0]
            quote = first["text"].rstrip(".")
            citation = {"evidence_id": first["id"], "quote": quote}
            return {"text": quote, "claims": [{"text": quote, "citations": [citation]}]}
        if "sql" in (request.response_schema or {}).get("properties", {}):
            question = request.input
            return {"sql": next(sql for asked, sql in SQL_CASES if asked == question) + " LIMIT 10"}
        labelled: list[dict[str, str | None]] = [expected for _, expected in EXTRACTION_CASES]
        labelled += [expected for _, expected in SLOT_CASES]
        found = [
            {"type": kind, "text": value}
            for expected in labelled
            for kind, value in expected.items()
            if value is not None and value in request.input
        ]
        return {"entities": found}

    return ModelProvider("llm", complete)


async def evaluate_rag(model: ModelProvider) -> dict[str, Any]:
    index = SearchProvider("index", keyword_search)

    @agent(requires=["answer.cited"])
    async def ask(ctx: Context, question: str) -> ReleaseResult:
        found = await answer_from_sources(ctx, question, [index], model=model)
        return await ctx.release(found.value, evidence=found.evidence)

    runtime = Runtime.development(
        providers=[index, model], agents=[ask], verifiers=[CitationVerifier("answer.cited")]
    )
    answered, abstained, cited_right = Case(), Case(), Case()
    for number, (question, expected) in enumerate(RAG_CASES):
        async with runtime.run(f"rag-{number}") as ctx:
            try:
                result = await ask(ctx, question)
            except Exception:
                result = None
        released = result is not None and result.decision is ReleaseDecision.RELEASE
        if expected is None:
            abstained.count(not released)
            continue
        answered.count(released)
        cited = {
            citation["evidence_id"]
            for claim in (result.value["claims"] if released and result else [])
            for citation in claim["citations"]
        }
        cited_right.count(expected in cited)
    return {
        "released_with_valid_citations": answered.rate,
        "cited_the_expected_document": cited_right.rate,
        "withheld_when_unanswerable": abstained.rate,
    }


async def evaluate_extraction(model: ModelProvider) -> dict[str, Any]:
    exact, missing_found = Case(), Case()
    async with Runtime.development(providers=[model]).run("extraction") as ctx:
        for text, expected in EXTRACTION_CASES:
            try:
                fields = await extract_document(ctx, text, INVOICE_FIELDS, model=model)
            except Exception:
                for _ in expected:
                    exact.count(False)
                continue
            for name, value in expected.items():
                exact.count(fields.text_of(name) == value)
                if value is None:
                    missing_found.count(name in fields.missing)
    return {"field_accuracy": exact.rate, "missing_field_detected": missing_found.rate}


async def evaluate_sql(model: ModelProvider) -> dict[str, Any]:
    database = sqlite3.connect(":memory:")
    database.executescript(
        "CREATE TABLE orders (id INTEGER, total REAL, status TEXT);"
        "INSERT INTO orders VALUES (1, 19.99, 'paid'), (2, 5.0, 'paid'), (3, 120.0, 'refunded');"
    )

    async def query(sql: SqlQuery) -> Mapping[str, Any]:
        cursor = database.execute(sql.sql)
        return {
            "columns": [c[0] for c in cursor.description],
            "rows": [list(row) for row in cursor.fetchmany(sql.maximum_rows)],
        }

    source = SqlProvider("warehouse", query)
    compliant, correct = Case(), Case()
    try:
        async with Runtime.development(providers=[model, source]).run("sql") as ctx:
            for question, gold in SQL_CASES:
                expected = [list(row) for row in database.execute(gold).fetchall()]
                try:
                    found = await ask_database(
                        ctx, question, model=model, source=source, policy=POLICY
                    )
                except Exception:
                    compliant.count(False)
                    correct.count(False)
                    continue
                compliant.count(not violations(found.sql, POLICY))
                correct.count(found.value["rows"] == expected)
    finally:
        database.close()
    return {"policy_compliant_sql": compliant.rate, "result_accuracy": correct.rate}


async def evaluate_slots(model: ModelProvider) -> dict[str, Any]:
    filled, questions = Case(), 0
    async with Runtime.development(providers=[model]).run("slots") as ctx:
        for messages, expected in SLOT_CASES:
            state = DialogueState({})
            for message in messages:
                try:
                    turn = await fill_slots(
                        ctx, message, state, fields=SLOT_FIELDS, required=SLOT_REQUIRED, model=model
                    )
                except Exception:
                    continue
                state = turn.state
                questions += len(turn.questions)
            for name, value in expected.items():
                filled.count(state.slots.get(name) == value)
    return {"slot_accuracy": filled.rate, "questions_asked": questions}


def loaded_chat(target: str) -> Chat:
    module, _, name = target.partition(":")
    chat: Chat = getattr(importlib.import_module(module), name)
    return chat


async def evaluate(model: ModelProvider, measured: bool) -> dict[str, Any]:
    return {
        "quality_measured": measured,
        "grounded_rag": await evaluate_rag(model),
        "document_extraction": await evaluate_extraction(model),
        "safe_sql": await evaluate_sql(model),
        "slot_filling": await evaluate_slots(model),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chat", help="module:function of an async prompt -> reply function")
    parser.add_argument("--json", type=Path)
    options = parser.parse_args()
    model = (
        offline_reference()
        if options.chat is None
        else chat_model("llm", loaded_chat(options.chat))
    )
    report = asyncio.run(evaluate(model, options.chat is not None))
    text = json.dumps(report, indent=2)
    print(text)
    if options.json:
        options.json.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
