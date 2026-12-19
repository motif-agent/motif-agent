import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from multi_agent_support import Recorded, echo
from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.ext.integrations.otel.export import span_file_provider
from tystio.agent.kernel.audit import AuditEvent
from tystio.agent.sdk import (
    Context,
    Diagnostic,
    ReleaseResult,
    Runtime,
    Verdict,
    VerificationResult,
    agent,
    block,
    register,
    verifier,
)

DIMENSION = "tree.ok"
SECRET = "secret customer detail"


@verifier(DIMENSION, verifier_id="tree-ok")
def passing(subject: Any, evidence: Any) -> VerificationResult:
    return VerificationResult(Verdict.PASS)


@verifier(DIMENSION, verifier_id="tree-ok")
def failing(subject: Any, evidence: Any) -> VerificationResult:
    return VerificationResult(Verdict.FAIL, (Diagnostic("too_rude"), Diagnostic("too_loud")))


@register("search", "lookup", key="query", key_scope="run")
async def lookup(query: str) -> dict[str, str]:
    return {"found": query}


@register("search", "explode", key="query", key_scope="run")
async def explode(query: str) -> dict[str, str]:
    raise ValueError(SECRET)


@block
async def research(ctx: Context, query: str) -> dict[str, str]:
    await ctx.model("m", {"query": query})
    found = await ctx.tool(lookup, query)
    return {"query": found["found"]}


@block
async def breaks(ctx: Context) -> dict[str, str]:
    return await ctx.tool(explode, "x")


@agent(requires=[DIMENSION])
async def leaf(ctx: Context, query: str) -> ReleaseResult:
    answer = await research(ctx, query)
    return await ctx.release(answer)


@agent(requires=[DIMENSION])
async def middle(ctx: Context) -> ReleaseResult:
    await leaf(ctx, "inner")
    return await ctx.release({"middle": 1})


@agent(requires=[DIMENSION], delegates_to=[leaf])
async def top(ctx: Context) -> ReleaseResult:
    await middle(ctx)
    await ctx.delegate(leaf, "delegated")
    return await ctx.release({"top": 1})


@agent
async def undeclared(ctx: Context) -> Any:
    return await ctx.delegate(leaf, "nope")


@agent
async def crashing(ctx: Context) -> Any:
    return await breaks(ctx)


AGENTS: Sequence[Any] = [leaf, middle, top, undeclared, crashing]


class SpanHarness:
    def __init__(self, *, failing_check: bool = False, **options: Any) -> None:
        self.exporter = InMemorySpanExporter()
        self.provider = TracerProvider()
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.bridge = OtelBridge(self.provider, **options)
        self.audit = Recorded()
        self.runtime = Runtime.development(
            models={"m": echo},
            agents=AGENTS,
            registered=[lookup, explode],
            verifiers=[failing if failing_check else passing],
            audit=self.audit,
            observers=[self.bridge],
            policy_scope="agent",
        )

    def spans(self, run_id: str | None = None) -> list[ReadableSpan]:
        return [
            s
            for s in self.exporter.get_finished_spans()
            if run_id is None or (s.attributes or {}).get("tystio.run_id") == run_id
        ]

    def named(self, prefix: str, run_id: str | None = None) -> list[ReadableSpan]:
        return [s for s in self.spans(run_id) if s.name.startswith(prefix)]


def attributes(span: ReadableSpan) -> dict[str, Any]:
    return dict(span.attributes or {})


def file_runtime(path: Path, *, failing_check: bool = False) -> tuple[Runtime, Recorded]:
    audit = Recorded()
    bridge = OtelBridge(span_file_provider(path), capture_bodies=False)
    runtime = Runtime.development(
        models={"m": echo},
        agents=AGENTS,
        registered=[lookup, explode],
        verifiers=[failing if failing_check else passing],
        audit=audit,
        observers=[bridge],
        policy_scope="agent",
    )
    return runtime, audit


def record_both(spans: Path, audit: Path, run_id: str, *, failing_check: bool = False) -> None:
    async def go() -> list[AuditEvent]:
        runtime, recorded = file_runtime(spans, failing_check=failing_check)
        async with runtime.run(run_id) as ctx:
            await top(ctx)
        return recorded.events

    sink = JsonlAuditSink(audit)
    for event in asyncio.run(go()):
        sink.append(event)
