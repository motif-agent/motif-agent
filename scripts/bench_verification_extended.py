import argparse
import asyncio
import gc
import json
import logging
import statistics
import time
import tracemalloc
import warnings
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import fields
from pathlib import Path
from typing import Any

from tystio.agent.blocks.generate import CitationVerifier
from tystio.agent.blocks.repository.model import ModelProvider, ModelRequest
from tystio.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.recipes.grounded_rag import answer_from_sources
from tystio.agent.sdk import (
    MODEL_ACTION,
    Context,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkWarning,
    SecurityConfig,
    Verdict,
    VerificationCalls,
    VerificationResult,
    agent,
    verifier,
)
from tystio.agent.sdk.execution.development import declared_registry
from tystio.agent.sdk.execution.limits import RuntimeLimits
from tystio.agent.sdk.execution.runtime import services_of

JUDGE = "judge-model"
JUDGE_ROUTE = (OperationKind.MODEL_CALL, JUDGE, MODEL_ACTION)
LIMIT_FIELDS = {f.name for f in fields(RuntimeLimits)}


class RateLimited(Exception): ...


class Provider:
    def __init__(self, latency_ms: float, capacity: int | None = None) -> None:
        self.latency = latency_ms / 1000
        self.capacity = capacity
        self.calls = 0
        self.bytes = 0
        self.in_flight = 0
        self.peak = 0
        self.rejected = 0

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        self.calls += 1
        self.bytes += len(content)
        if self.capacity is not None and self.in_flight >= self.capacity:
            self.rejected += 1
            raise RateLimited("429 too many requests")
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            await asyncio.sleep(self.latency)
        finally:
            self.in_flight -= 1
        request = json.loads(content)
        return json.dumps({"ok": "bad" not in request.get("flags", [])}).encode()


def judge(index: int, dimension: str | None = None) -> Any:
    async def check(
        calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> Verdict:
        value = json.loads(subject.content)
        flags = value.get("flags", []) if isinstance(value, dict) else []
        reply = await calls.invoke(JUDGE, MODEL_ACTION, {"check": index, "flags": flags})
        return Verdict.PASS if reply["ok"] else Verdict.FAIL

    check.__name__ = f"judge_{index}"
    return verifier(
        dimension or f"bench.judge_{index}", verifier_id=f"judge-{index}", mediated=True
    )(check)


def grounded(calls_seen: list[int]) -> Any:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        calls_seen.append(sum(len(item.content) for item in evidence))
        if not evidence:
            return VerificationResult(Verdict.UNKNOWN)
        claim = json.loads(subject.content)["claim"]
        found = any(claim.encode() in item.content for item in evidence)
        return VerificationResult(Verdict.PASS if found else Verdict.FAIL)

    return verifier("bench.grounded", verifier_id="grounded", mediated=False)(check)


def runtime(
    verifiers: Sequence[Any],
    provider: Any,
    *,
    agents: Sequence[Any] = (),
    require: Sequence[str] = (),
    in_flight: int | None = None,
) -> Runtime:
    limits: dict[str, Any] = {}
    if in_flight is not None and "max_verifications_in_flight" in LIMIT_FIELDS:
        limits["max_verifications_in_flight"] = in_flight
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.local(
            registry=declared_registry(agents, verifiers, frozenset(require)),
            verifiers=verifiers,
            policy_layers=[PolicyLayer("bench", required_dimensions=frozenset(require))],
            security=SecurityConfig.development(),
            adapters={JUDGE_ROUTE: provider},
            agents=agents,
            limits=RuntimeLimits(**limits),
        )


def percentiles(latencies: list[float]) -> dict[str, float]:
    cuts = statistics.quantiles(latencies, n=100, method="inclusive")
    return {
        "p50_ms": round(cuts[49], 2),
        "p95_ms": round(cuts[94], 2),
        "p99_ms": round(cuts[98], 2),
    }


async def timed(
    count: int, concurrency: int, one: Callable[[int], Awaitable[ReleaseResult]]
) -> tuple[list[float], list[ReleaseResult], float]:
    slots = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    results: list[ReleaseResult] = []

    async def run(index: int) -> None:
        async with slots:
            started = time.perf_counter()
            results.append(await one(index))
            latencies.append((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    await asyncio.gather(*(run(i) for i in range(count)))
    return latencies, results, time.perf_counter() - started


def decisions(results: Sequence[ReleaseResult]) -> dict[str, int]:
    return dict(Counter(result.decision.value for result in results))


NESTED_DIMENSIONS = [f"bench.judge_{i}" for i in range(4)]


@agent(requires=NESTED_DIMENSIONS)
async def child_agent(ctx: Context, value: dict[str, Any]) -> ReleaseResult:
    return await ctx.release(value)


@agent(requires=NESTED_DIMENSIONS)
async def nested_parent(ctx: Context, value: dict[str, Any]) -> ReleaseResult:
    return await child_agent(ctx, value)


@agent(requires=NESTED_DIMENSIONS)
async def fan_out_parent(ctx: Context, value: dict[str, Any]) -> ReleaseResult:
    parts = [{**value, "part": i} for i in range(4)]
    inner = await ctx.parallel(*(lambda p=p: child_agent(ctx, p) for p in parts))
    if any(r.decision is not ReleaseDecision.RELEASE for r in inner):
        return await ctx.release({**value, "flags": ["bad"]})
    return await ctx.release({**value, "parts": [r.value for r in inner]})


async def agents_scenario(name: str, parent: Any, quick: bool) -> dict[str, Any]:
    provider = Provider(20)
    agents = [child_agent, nested_parent, fan_out_parent]
    rt = runtime([judge(i) for i in range(4)], provider, agents=agents)
    count = 10 if quick else 40

    async def one(index: int) -> ReleaseResult:
        async with rt.run(f"{name}-{index}") as ctx:
            result: ReleaseResult = await parent(ctx, {"answer": index})
            return result

    latencies, results, elapsed = await timed(count, 8, one)
    return {
        "scenario": name,
        **percentiles(latencies),
        "rps": round(count / elapsed, 1),
        "model_calls_per_request": provider.calls / count,
        "peak_provider_concurrency": provider.peak,
        "decisions": decisions(results),
    }


async def long_running(quick: bool) -> dict[str, Any]:
    provider = Provider(0)
    rules = [
        verifier(f"bench.rule_{i}", verifier_id=f"rule-{i}", mediated=False)(
            lambda subject, evidence: VerificationResult(Verdict.PASS)
        )
        for i in range(4)
    ]
    rt = runtime(
        [*rules, judge(0)], provider, require=[v.dimension_id for v in rules] + ["bench.judge_0"]
    )
    rounds = 4 if quick else 10
    per_round = 250 if quick else 1000
    gc.collect()
    tracemalloc.start()
    samples = []
    started = time.perf_counter()
    for block in range(rounds):
        for index in range(per_round):
            async with rt.run(f"long-{block}-{index}") as ctx:
                result = await ctx.release({"answer": index})
                assert result.decision is ReleaseDecision.RELEASE
        gc.collect()
        current, _ = tracemalloc.get_traced_memory()
        samples.append(round(current / 1024, 1))
    elapsed = time.perf_counter() - started
    tracemalloc.stop()
    return {
        "scenario": "long-running",
        "runs": rounds * per_round,
        "rps": round(rounds * per_round / elapsed, 1),
        "retained_kb_after_each_block": samples,
        "growth_kb_after_first_block": round(samples[-1] - samples[0], 1),
    }


async def large_evidence(quick: bool) -> dict[str, Any]:
    seen: list[int] = []
    provider = Provider(0)
    rt = runtime([grounded(seen)], provider, require=["bench.grounded"])
    documents = [{"text": "x" * (1024 * 1024) + f" claim-{i}"} for i in range(5)]
    count = 5 if quick else 20
    latencies = []
    gc.collect()
    tracemalloc.start()
    for index in range(count):
        started = time.perf_counter()
        async with rt.run(f"evidence-{index}") as ctx:
            value = {"claim": "claim-3"}
            await ctx.verify("bench.grounded", value, documents)
            result = await ctx.release(value, evidence=documents)
            assert result.decision is ReleaseDecision.RELEASE
        latencies.append((time.perf_counter() - started) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "scenario": "large-evidence-5x1MB-verify-then-release",
        **percentiles(latencies),
        "verifier_runs_per_request": len(seen) / count,
        "peak_traced_mb": round(peak / 1024 / 1024, 1),
    }


async def evidence_change(quick: bool) -> dict[str, Any]:
    seen: list[int] = []
    rt = runtime([grounded(seen)], Provider(0), require=["bench.grounded"])
    count = 50 if quick else 200
    wrong = 0
    for index in range(count):
        async with rt.run(f"change-{index}") as ctx:
            value = {"claim": "refund"}
            await ctx.verify("bench.grounded", value, [{"text": "refund within 14 days"}])
            result = await ctx.release(value, evidence=[{"text": "no longer offered"}])
            wrong += result.decision is ReleaseDecision.RELEASE
    return {
        "scenario": "evidence-changed-before-release",
        "verifier_runs_per_request": len(seen) / count,
        "wrong_releases": wrong,
        "requests": count,
    }


async def rate_limited(name: str, in_flight: int | None, quick: bool) -> dict[str, Any]:
    provider = Provider(20, capacity=32)
    judges = [judge(i) for i in range(4)]
    rt = runtime(judges, provider, require=[j.dimension_id for j in judges], in_flight=in_flight)
    count = 64 if quick else 256

    async def one(index: int) -> ReleaseResult:
        async with rt.run(f"{name}-{index}") as ctx:
            return await ctx.release({"answer": index, "flags": ["bad"] if index % 2 else []})

    latencies, results, elapsed = await timed(count, 64, one)
    return {
        "scenario": name,
        **percentiles(latencies),
        "rps": round(count / elapsed, 1),
        "provider_peak": provider.peak,
        "provider_rejections": provider.rejected,
        "decisions": decisions(results),
        "wrong_releases": sum(
            r.decision is ReleaseDecision.RELEASE and "bad" in json.dumps(r.value) for r in results
        ),
    }


async def cancellation(quick: bool) -> dict[str, Any]:
    provider = Provider(30)
    judges = [judge(i) for i in range(4)]
    rt = runtime(judges, provider, require=[j.dimension_id for j in judges])
    count = 32 if quick else 128
    before = len(asyncio.all_tasks())

    async def one(index: int) -> ReleaseResult | None:
        async with rt.run(f"cancel-{index}") as ctx:
            return await ctx.release({"answer": index, "flags": ["bad"] if index % 2 else []})

    tasks = [asyncio.create_task(one(i)) for i in range(count)]
    await asyncio.sleep(0.01)
    for task in tasks[::2]:
        task.cancel()
    finished = await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(0.05)
    released = [r for r in finished if isinstance(r, ReleaseResult)]
    slots = getattr(rt, "verification_slots", None)
    return {
        "scenario": "cancel-half-mid-verification",
        "cancelled": sum(isinstance(r, asyncio.CancelledError) for r in finished),
        "completed": len(released),
        "wrong_releases": sum(
            r.decision is ReleaseDecision.RELEASE and "bad" in json.dumps(r.value) for r in released
        ),
        "leftover_tasks": len(asyncio.all_tasks()) - before,
        "provider_in_flight_after": provider.in_flight,
        "slots_in_flight_after": None if slots is None else slots.in_flight,
        "outstanding_permits_after": len(services_of(rt).kernel._outstanding),
    }


RAG_CORPUS = tuple(
    Document(f"doc-{n}", f"Policy {n}: items of kind {n} can be returned within {n} days.")
    for n in range(50)
)


def rag_search(name: str, latency_ms: float, down: bool, calls: list[str]) -> SearchProvider:
    async def search(request: SearchRequest) -> list[Document]:
        calls.append(name)
        await asyncio.sleep(latency_ms / 1000)
        if down:
            raise ConnectionError(f"{name} is down")
        return list(RAG_CORPUS[: request.limit])

    return SearchProvider(name, search)


def rag_writer(latency_ms: float, calls: list[str]) -> ModelProvider:
    async def complete(request: ModelRequest) -> dict[str, Any]:
        calls.append("writer")
        await asyncio.sleep(latency_ms / 1000)
        first = request.input["documents"][0]
        quote = first["text"].split(":")[1].strip()
        citation = {"evidence_id": first["id"], "quote": quote}
        return {"text": quote, "claims": [{"text": quote, "citations": [citation]}]}

    return ModelProvider("writer", complete)


async def recipe_rag(name: str, down_sources: int, quick: bool) -> dict[str, Any]:
    calls: list[str] = []
    sources = [rag_search(f"index-{n}", 10, n < down_sources, calls) for n in range(3)]
    writer = rag_writer(20, calls)

    @agent(requires=["answer.cited"])
    async def ask(ctx: Context, question: str) -> ReleaseResult:
        found = await answer_from_sources(ctx, question, sources, model=writer)
        return await ctx.release(found.value, evidence=found.evidence)

    rt = Runtime.development(
        providers=[*sources, writer], agents=[ask], verifiers=[CitationVerifier("answer.cited")]
    )
    count = 40 if quick else 400

    async def one(index: int) -> ReleaseResult:
        async with rt.run(f"{name}-{index}") as ctx:
            return await ask(ctx, "return policy?")

    latencies, results, elapsed = await timed(count, 32, one)
    return {
        "scenario": name,
        **percentiles(latencies),
        "rps": round(count / elapsed, 1),
        "model_calls_per_request": calls.count("writer") / count,
        "search_calls_per_request": (len(calls) - calls.count("writer")) / count,
        "decisions": decisions(results),
    }


async def main_async(quick: bool) -> list[dict[str, Any]]:
    runs: list[Callable[[], Awaitable[dict[str, Any]]]] = [
        lambda: agents_scenario("nested-agents-4llm-20ms", nested_parent, quick),
        lambda: agents_scenario("parallel-agents-4x4llm-20ms", fan_out_parent, quick),
        lambda: long_running(quick),
        lambda: large_evidence(quick),
        lambda: evidence_change(quick),
        lambda: rate_limited("rate-limit-cap32-default", None, quick),
        lambda: rate_limited("rate-limit-cap32-in-flight-32", 32, quick),
        lambda: cancellation(quick),
        lambda: recipe_rag("recipe-rag-3sources-cap32", 0, quick),
        lambda: recipe_rag("recipe-rag-1of3-sources-down-cap32", 1, quick),
    ]
    results = []
    for run in runs:
        measured = await run()
        print(json.dumps(measured), flush=True)
        results.append(measured)
    return results


LEFTOVER_FIELDS = (
    "wrong_releases",
    "leftover_tasks",
    "provider_in_flight_after",
    "slots_in_flight_after",
    "outstanding_permits_after",
)


def failures(results: Sequence[dict[str, Any]]) -> list[str]:
    """Scenarios with a wrong release or work left behind; speed never fails a run."""
    return [
        str(result["scenario"])
        for result in results
        if any(result.get(name) for name in LEFTOVER_FIELDS)
    ]


def main() -> int:
    logging.getLogger("tystio.agent.sdk.security.signing").setLevel(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    results = asyncio.run(main_async(args.quick))
    if args.json:
        args.json.write_text(json.dumps(results, indent=2))
    wrong = failures(results)
    for name in wrong:
        print(f"FAIL {name}: a wrong release or work left behind")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
