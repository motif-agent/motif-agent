"""Recipe benchmark: the same agents written with recipes and with standard blocks only.

Each pair does the same work against the same in-process fake providers, so the numbers
show what a recipe adds or saves: lines the developer writes, model and search calls,
latency (p50/p95/p99), runs per second under concurrency and peak traced memory. The fake
model answers after a fixed delay; it says nothing about answer quality.
Run with ``uv run python scripts/bench_recipes.py [--quick] [--json PATH]``.
"""

import argparse
import asyncio
import inspect
import json
import statistics
import time
import tracemalloc
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from motif.agent.blocks import json_value
from motif.agent.blocks.answer import answer
from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.extract import EntityType, SpanInSourceVerifier, extract
from motif.agent.blocks.generate import CitationVerifier
from motif.agent.blocks.merge_ranked import merge_ranked
from motif.agent.blocks.pack_context import pack_context
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest
from motif.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from motif.agent.blocks.retrieve import retrieve
from motif.agent.recipes.document_extraction import extract_document
from motif.agent.recipes.grounded_rag import answer_from_sources
from motif.agent.sdk import AuditEvent, Context, ReleaseResult, Runtime, agent

VARIANTS = ("with_blocks", "with_recipe")
CITED = "answer.cited"
SPANS = "fields.in_source"
CORPUS = tuple(
    Document(f"doc-{n}", f"Policy {n}: items of kind {n} can be returned within {n} days.")
    for n in range(200)
)


@dataclass
class Counter:
    calls: dict[str, int] = field(default_factory=dict)
    events: int = 0

    def count(self, name: str) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1

    def observe(self, event: AuditEvent) -> None:
        self.events += 1


def search_provider(name: str, counter: Counter, latency: float, offset: int) -> SearchProvider:
    async def search(request: SearchRequest) -> list[Document]:
        counter.count(name)
        await asyncio.sleep(latency)
        return list(CORPUS[offset : offset + request.limit])

    return SearchProvider(name, search)


def writer(counter: Counter, latency: float) -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        counter.count("writer")
        await asyncio.sleep(latency)
        first = request.input["documents"][0]
        quote = first["text"].split(":")[1].strip()
        citation = {"evidence_id": first["id"], "quote": quote}
        return {"text": quote, "claims": [{"text": quote, "citations": [citation]}]}

    return ModelProvider("writer", complete)


def reader(counter: Counter, latency: float) -> ModelProvider:
    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        counter.count("reader")
        await asyncio.sleep(latency)
        return {"entities": []}

    return ModelProvider("reader", complete)


def rag_agents(
    sources: Sequence[SearchProvider], model: ModelProvider
) -> tuple[Callable[..., Awaitable[ReleaseResult]], Callable[..., Awaitable[ReleaseResult]]]:
    @agent(requires=[CITED])
    async def with_recipe(ctx: Context, question: str) -> ReleaseResult:
        found = await answer_from_sources(ctx, question, sources, model=model)
        return await ctx.release(found.value, evidence=found.evidence)

    @agent(requires=[CITED])
    async def with_blocks(ctx: Context, question: str) -> ReleaseResult:
        rankings = await ctx.parallel(
            *(retrieve(ctx, question, source=source, limit=20) for source in sources)
        )
        fused = await merge_ranked(ctx, rankings, limit=5)
        context = await pack_context(ctx, fused, budget=6000)
        found = await answer(ctx, model, question, context.documents, attempts=2)
        evidence = [json_value(context.documents)]
        return await ctx.release(json_value(found), evidence=evidence)

    return with_recipe, with_blocks


FIELDS = (EntityType("days", patterns=(r"\d+ days",)), EntityType("party", "who returns"))


def extraction_agents(
    model: ModelProvider, text: str
) -> tuple[Callable[..., Awaitable[ReleaseResult]], Callable[..., Awaitable[ReleaseResult]]]:
    @agent(requires=[SPANS])
    async def with_recipe(ctx: Context) -> ReleaseResult:
        fields = await extract_document(ctx, text, FIELDS, model=model, multiple=["days"])
        return await ctx.release(fields.value, evidence=fields.evidence)

    @agent(requires=[SPANS])
    async def with_blocks(ctx: Context) -> ReleaseResult:
        pieces = await chunk(ctx, text, size=4000, overlap=200, document_id="document")
        found = await ctx.parallel(
            *(extract(ctx, piece.text, FIELDS, model=model, attempts=2) for piece in pieces),
            limit=4,
        )
        entities: dict[tuple[str, int, int], dict[str, Any]] = {}
        for piece, extraction in zip(pieces, found, strict=True):
            offset = piece.metadata["start"]
            for entity in extraction.entities:
                start, end = offset + entity.start, offset + entity.end
                entities.setdefault(
                    (entity.type, start, end),
                    {
                        "type": entity.type,
                        "text": entity.text,
                        "start": start,
                        "end": end,
                        "evidence_id": "document",
                    },
                )
        ordered = sorted(entities.values(), key=lambda e: (e["start"], e["end"]))
        texts = {
            t.name: sorted({e["text"] for e in ordered if e["type"] == t.name}) for t in FIELDS
        }
        missing = [name for name, values in texts.items() if not values]
        value = {"values": texts, "entities": ordered, "missing": missing}
        return await ctx.release(value, evidence=[{"document": text}])

    return with_recipe, with_blocks


def code_lines(function: Callable[..., Any]) -> int:
    source = inspect.getsource(function)
    return sum(
        1 for line in source.splitlines() if line.strip() and not line.strip().startswith("@")
    )


def percentile(samples: Sequence[float], share: float) -> float:
    ordered = sorted(samples)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


async def measured(
    runtime: Runtime,
    entry: Callable[..., Awaitable[ReleaseResult]],
    args: tuple[Any, ...],
    runs: int,
    concurrency: int,
) -> dict[str, float]:
    latencies: list[float] = []
    slots = asyncio.Semaphore(concurrency)

    async def one(number: int) -> None:
        async with slots:
            started = time.perf_counter()
            async with runtime.run(f"{entry.__name__}-{number}") as ctx:
                result = await entry(ctx, *args)
            latencies.append(time.perf_counter() - started)
            assert result.decision.value == "release", result

    tracemalloc.start()
    began = time.perf_counter()
    await asyncio.gather(*(one(n) for n in range(runs)))
    elapsed = time.perf_counter() - began
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return {
        "p50_ms": statistics.median(latencies) * 1000,
        "p95_ms": percentile(latencies, 0.95) * 1000,
        "p99_ms": percentile(latencies, 0.99) * 1000,
        "runs_per_second": runs / elapsed,
        "peak_kib": peak / 1024,
    }


async def scenario_rag(runs: int, concurrency: int, latency: float) -> dict[str, Any]:
    report: dict[str, Any] = {}
    for variant in VARIANTS:
        counter = Counter()
        sources = [search_provider(f"index-{n}", counter, latency, n * 3) for n in range(2)]
        model = writer(counter, latency)
        agents = dict(zip(("with_recipe", "with_blocks"), rag_agents(sources, model), strict=True))
        runtime = Runtime.development(
            providers=[*sources, model],
            agents=list(agents.values()),
            verifiers=[CitationVerifier(CITED)],
            observers=[counter],
        )
        stats = await measured(runtime, agents[variant], ("return policy?",), runs, concurrency)
        report[variant] = {
            **stats,
            "code_lines": code_lines(agents[variant]),
            "calls_per_run": {k: v / runs for k, v in sorted(counter.calls.items())},
            "audit_events_per_run": counter.events / runs,
        }
    return report


async def scenario_extraction(runs: int, concurrency: int, latency: float) -> dict[str, Any]:
    text = " ".join(f"Clause {n}: customers return within {n % 30 + 1} days." for n in range(800))
    report: dict[str, Any] = {"document_chars": len(text)}
    for variant in VARIANTS:
        counter = Counter()
        model = reader(counter, latency)
        agents = dict(
            zip(("with_recipe", "with_blocks"), extraction_agents(model, text), strict=True)
        )
        runtime = Runtime.development(
            providers=[model],
            agents=list(agents.values()),
            verifiers=[SpanInSourceVerifier(SPANS, source_field=None)],
            observers=[counter],
        )
        stats = await measured(runtime, agents[variant], (), runs, concurrency)
        report[variant] = {
            **stats,
            "code_lines": code_lines(agents[variant]),
            "calls_per_run": {k: v / runs for k, v in sorted(counter.calls.items())},
            "audit_events_per_run": counter.events / runs,
        }
    return report


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--json", type=Path)
    options = parser.parse_args()
    runs, concurrency = (40, 8) if options.quick else (400, 32)
    latency = 0.005
    report = {
        "runs": runs,
        "concurrency": concurrency,
        "provider_latency_ms": latency * 1000,
        "grounded_rag": await scenario_rag(runs, concurrency, latency),
        "document_extraction": await scenario_extraction(runs // 4, concurrency, latency),
    }
    text = json.dumps(report, indent=2)
    print(text)
    if options.json:
        options.json.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
