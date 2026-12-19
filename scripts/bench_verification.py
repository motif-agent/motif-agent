import argparse
import asyncio
import gc
import json
import logging
import statistics
import tempfile
import time
import tracemalloc
import warnings
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink
from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.ext.audit.sqlite import SqliteAuditSink
from tystio.agent.kernel.audit import AuditEvent
from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.sdk import (
    MODEL_ACTION,
    ReleaseDecision,
    Runtime,
    SdkWarning,
    Verdict,
    VerificationCalls,
    VerificationResult,
    verifier,
)

JUDGE = "judge-model"


@dataclass
class Counters:
    model_calls: int = 0
    model_bytes: int = 0
    verifier_runs: int = 0
    in_flight: int = 0
    peak_in_flight: int = 0


@dataclass
class Scenario:
    name: str
    deterministic: int = 1
    model_based: int = 0
    latency_ms: float = 0.0
    subject_kb: int = 1
    concurrency: int = 1
    requests: int = 200
    audit: str = "memory"
    releases_per_run: int = 1
    failing: int = 0
    labeled: bool = False
    provider_down_every: int = 0


@dataclass
class Measurement:
    name: str
    params: dict[str, Any]
    p50_ms: float
    p95_ms: float
    p99_ms: float
    throughput_rps: float
    model_calls_per_request: float
    model_bytes_per_request: float
    verifier_runs_per_request: float
    peak_model_concurrency: int
    loop_lag_max_ms: float
    peak_traced_kb: float | None
    decisions: dict[str, int] = field(default_factory=dict)
    wrong_releases: int = 0
    wrong_blocks: int = 0
    defective: int = 0
    detected: int = 0


class MemorySink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)


def _verifiers(scenario: Scenario, counters: Counters) -> list[Any]:
    built: list[Any] = []
    for index in range(scenario.deterministic):
        built.append(_deterministic(index, counters, fails=index < scenario.failing))
    for index in range(scenario.model_based):
        built.append(_model_based(index, counters))
    return built


def _deterministic(index: int, counters: Counters, *, fails: bool) -> Any:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        counters.verifier_runs += 1
        value = json.loads(subject.content)
        ok = isinstance(value, dict) and "answer" in value and not fails
        ok = ok and f"rule-{index}" not in value.get("defects", ())
        return VerificationResult(Verdict.PASS if ok else Verdict.FAIL)

    check.__name__ = f"rule_{index}"
    return verifier(f"bench.rule_{index}", verifier_id=f"rule-{index}", mediated=False)(check)


def _model_based(index: int, counters: Counters) -> Any:
    async def judge(
        calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> Verdict:
        counters.verifier_runs += 1
        value = json.loads(subject.content)
        request = {"check": index, "subject": subject.digest, "flags": value.get("defects", [])}
        reply = await calls.invoke(JUDGE, MODEL_ACTION, request)
        return Verdict.PASS if reply.get("ok") else Verdict.FAIL

    judge.__name__ = f"judge_{index}"
    return verifier(f"bench.judge_{index}", verifier_id=f"judge-{index}", mediated=True)(judge)


def _judge_adapter(
    scenario: Scenario, counters: Counters
) -> Callable[[bytes, Operation], Awaitable[bytes]]:
    async def adapter(content: bytes, operation: Operation) -> bytes:
        counters.model_calls += 1
        counters.model_bytes += len(content)
        counters.in_flight += 1
        counters.peak_in_flight = max(counters.peak_in_flight, counters.in_flight)
        try:
            if scenario.latency_ms:
                await asyncio.sleep(scenario.latency_ms / 1000)
        finally:
            counters.in_flight -= 1
        request = json.loads(content)
        flags = request.get("flags", [])
        if "provider-down" in flags and request["check"] == 0:
            raise TimeoutError("judge-model did not answer in time")
        return json.dumps({"ok": f"judge-{request['check']}" not in flags}).encode()

    return adapter


def _audit_sink(kind: str, directory: Path) -> Any:
    if kind == "none":
        return None
    if kind == "memory":
        return MemorySink()
    if kind == "jsonl":
        return JsonlAuditSink(directory / "audit.jsonl")
    if kind == "jsonl-nofsync":
        return JsonlAuditSink(directory / "audit.jsonl", durable=False)
    if kind == "async-jsonl":
        return AsyncJsonlAuditSink(directory / "audit.jsonl")
    if kind == "sqlite":
        return SqliteAuditSink(directory / "audit.sqlite")
    raise ValueError(kind)


def _defects(scenario: Scenario, request: int) -> list[str]:
    flags = []
    if scenario.provider_down_every and request % scenario.provider_down_every == 1:
        flags.append("provider-down")
    if scenario.labeled:
        checks = [f"rule-{i}" for i in range(scenario.deterministic)]
        checks += [f"judge-{i}" for i in range(scenario.model_based)]
        slot = request % (len(checks) * 2)
        if slot < len(checks):
            flags.append(checks[slot])
    return flags


def _subject(scenario: Scenario, request: int) -> dict[str, Any]:
    filler = "x" * max(0, scenario.subject_kb * 1024 - 64)
    value: dict[str, Any] = {"answer": f"answer {request}", "body": filler}
    defects = _defects(scenario, request)
    if defects:
        value["defects"] = defects
    return value


async def _loop_lag(stop: asyncio.Event, worst: list[float]) -> None:
    interval = 0.005
    while not stop.is_set():
        started = time.perf_counter()
        await asyncio.sleep(interval)
        worst[0] = max(worst[0], (time.perf_counter() - started - interval) * 1000)


async def measure(scenario: Scenario, *, trace_memory: bool = True) -> Measurement:
    counters = Counters()
    verifiers = _verifiers(scenario, counters)
    required = [v.dimension_id for v in verifiers]
    with tempfile.TemporaryDirectory() as raw:
        sink = _audit_sink(scenario.audit, Path(raw))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SdkWarning)
            runtime = Runtime.development(
                verifiers=verifiers,
                require=required,
                adapters={
                    (OperationKind.MODEL_CALL, JUDGE, MODEL_ACTION): _judge_adapter(
                        scenario, counters
                    )
                },
                audit=sink,
            )
        latencies: list[float] = []
        decisions: Counter[str] = Counter()
        wrong = 0
        wrong_blocks = 0
        defective = 0
        detected = 0
        semaphore = asyncio.Semaphore(scenario.concurrency)

        async def one(request: int) -> None:
            nonlocal wrong, wrong_blocks, defective, detected
            await asyncio.sleep(0)
            async with semaphore:
                started = time.perf_counter()
                async with runtime.run(f"bench-{scenario.name}-{request}") as ctx:
                    value = _subject(scenario, request)
                    result = await ctx.release(value)
                    for _ in range(scenario.releases_per_run - 1):
                        result = await ctx.release(value)
                latencies.append((time.perf_counter() - started) * 1000)
                decisions[result.decision.value] += 1
                released = result.decision is ReleaseDecision.RELEASE
                should_withhold = bool(scenario.failing or _defects(scenario, request))
                defective += should_withhold
                detected += should_withhold and not released
                wrong += should_withhold and released
                wrong_blocks += not should_withhold and not released

        gc.collect()
        if trace_memory:
            tracemalloc.start()
        stop = asyncio.Event()
        lag = [0.0]
        lag_task = asyncio.create_task(_loop_lag(stop, lag))
        started = time.perf_counter()
        if scenario.concurrency == 1:
            for index in range(scenario.requests):
                await one(index)
        else:
            await asyncio.gather(*(one(index) for index in range(scenario.requests)))
        elapsed = time.perf_counter() - started
        stop.set()
        await lag_task
        peak: int | None = None
        if trace_memory:
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        closer = getattr(sink, "aclose", None)
        if closer is not None:
            await closer()
        else:
            close = getattr(sink, "close", None)
            if close is not None:
                close()
    ordered = sorted(latencies)

    def pct(q: float) -> float:
        return ordered[min(len(ordered) - 1, int(q * len(ordered)))]

    return Measurement(
        name=scenario.name,
        params=asdict(scenario),
        p50_ms=round(statistics.median(ordered), 3),
        p95_ms=round(pct(0.95), 3),
        p99_ms=round(pct(0.99), 3),
        throughput_rps=round(scenario.requests / elapsed, 1),
        model_calls_per_request=counters.model_calls / scenario.requests,
        model_bytes_per_request=round(counters.model_bytes / scenario.requests, 1),
        verifier_runs_per_request=counters.verifier_runs / scenario.requests,
        peak_model_concurrency=counters.peak_in_flight,
        loop_lag_max_ms=round(lag[0], 2),
        peak_traced_kb=None if peak is None else round(peak / 1024, 1),
        decisions=dict(decisions),
        wrong_releases=wrong,
        wrong_blocks=wrong_blocks,
        defective=defective,
        detected=detected,
    )


def scenarios(quick: bool) -> list[Scenario]:
    n = 40 if quick else 200
    return [
        Scenario("det-1", deterministic=1, requests=n),
        Scenario("det-4", deterministic=4, requests=n),
        Scenario("det-16", deterministic=16, requests=n),
        Scenario("det-4-subject-256kb", deterministic=4, subject_kb=256, requests=n // 4),
        Scenario("det-4-subject-2mb", deterministic=4, subject_kb=2048, requests=max(5, n // 20)),
        Scenario("det-4-release-x5", deterministic=4, releases_per_run=5, requests=n),
        Scenario("det-4-one-fails", deterministic=4, failing=1, requests=n),
        Scenario("llm-1-50ms", deterministic=0, model_based=1, latency_ms=50, requests=n // 4),
        Scenario("llm-4-50ms", deterministic=0, model_based=4, latency_ms=50, requests=n // 4),
        Scenario(
            "mixed-2det-4llm-50ms",
            deterministic=2,
            model_based=4,
            latency_ms=50,
            requests=n // 4,
        ),
        Scenario(
            "llm-4-50ms-c32",
            deterministic=0,
            model_based=4,
            latency_ms=50,
            concurrency=32,
            requests=n,
        ),
        Scenario("det-4-c32", deterministic=4, concurrency=32, requests=n),
        Scenario("det-4-audit-none", deterministic=4, audit="none", requests=n),
        Scenario("det-4-audit-jsonl", deterministic=4, audit="jsonl", requests=n // 4),
        Scenario("det-4-audit-jsonl-nofsync", deterministic=4, audit="jsonl-nofsync", requests=n),
        Scenario(
            "det-4-audit-async-jsonl",
            deterministic=4,
            audit="async-jsonl",
            concurrency=32,
            requests=n // 4,
        ),
        Scenario("det-4-audit-sqlite", deterministic=4, audit="sqlite", requests=n // 4),
        Scenario(
            "labeled-2det-4llm-20ms",
            deterministic=2,
            model_based=4,
            latency_ms=20,
            labeled=True,
            concurrency=8,
            requests=n,
        ),
        Scenario(
            "provider-down-4llm-20ms",
            deterministic=0,
            model_based=4,
            latency_ms=20,
            provider_down_every=3,
            concurrency=8,
            requests=n,
        ),
        Scenario(
            "strong-8llm-50ms",
            deterministic=2,
            model_based=8,
            latency_ms=50,
            requests=n // 8,
        ),
        Scenario(
            "strong-16llm-50ms",
            deterministic=2,
            model_based=16,
            latency_ms=50,
            requests=n // 8,
        ),
        Scenario(
            "strong-8llm-50ms-c16",
            deterministic=2,
            model_based=8,
            latency_ms=50,
            concurrency=16,
            requests=n // 2,
        ),
    ]


def mixed_load(quick: bool) -> tuple[Scenario, Scenario]:
    n = 40 if quick else 200
    heavy = Scenario(
        "mixed-load:strong-8llm-50ms",
        deterministic=2,
        model_based=8,
        latency_ms=50,
        concurrency=16,
        requests=n // 2,
    )
    light = Scenario("mixed-load:light-1det", deterministic=1, concurrency=16, requests=n * 2)
    return heavy, light


def _memory(measured: Measurement) -> str:
    if measured.peak_traced_kb is None:
        return f"{'n/a':>11}"
    return f"{measured.peak_traced_kb:9.1f}KB"


def _report(measured: Measurement) -> None:
    print(
        f"{measured.name:28} p50={measured.p50_ms:8.2f} p95={measured.p95_ms:8.2f} "
        f"p99={measured.p99_ms:8.2f}ms rps={measured.throughput_rps:8.1f} "
        f"calls/req={measured.model_calls_per_request:4.1f} "
        f"verifies/req={measured.verifier_runs_per_request:4.1f} "
        f"peak_llm={measured.peak_model_concurrency:3d} lag={measured.loop_lag_max_ms:7.2f}ms "
        f"mem={_memory(measured)} {measured.decisions} "
        f"wrong_release={measured.wrong_releases} wrong_block={measured.wrong_blocks} "
        f"detected={measured.detected}/{measured.defective}",
        flush=True,
    )


async def main_async(quick: bool, only: str | None) -> list[Measurement]:
    results = []
    for scenario in scenarios(quick):
        if only and only not in scenario.name:
            continue
        measured = await measure(scenario)
        results.append(measured)
        _report(measured)
    if not only or "mixed-load" in only:
        heavy, light = mixed_load(quick)
        shared = await asyncio.gather(
            measure(heavy, trace_memory=False), measure(light, trace_memory=False)
        )
        for measured in shared:
            results.append(measured)
            _report(measured)
    return results


def failures(results: Sequence[Measurement]) -> list[str]:
    """Scenarios that released or blocked the wrong answers; speed never fails a run."""
    return [result.name for result in results if result.wrong_releases or result.wrong_blocks]


def main() -> int:
    logging.getLogger("tystio.agent.sdk.security.signing").setLevel(logging.ERROR)
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--only")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    results = asyncio.run(main_async(args.quick, args.only))
    if args.json:
        args.json.write_text(json.dumps([asdict(r) for r in results], indent=2))
    wrong = failures(results)
    for name in wrong:
        print(f"FAIL {name}: a wrong release or block")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
