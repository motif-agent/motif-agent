import asyncio
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app_support import MODEL_PERMISSION, TEST_PRINCIPAL, secure_kwargs
from tystio.agent import App
from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink, ThreadedAuditSink
from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.kernel.audit import AuditEvent
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.sdk import Context, ReleaseDecision, ReleaseResult, ToolOutcomeUnconfirmed
from tystio.agent.sdk.audit.emitter import (
    AUDIT_UNAVAILABLE,
    RUN_IDENTITY_ATTRIBUTE,
    AuditWriteFailed,
)
from tystio.agent.sdk.execution.runtime import services_of

STALL_LIMIT_SECONDS = 5.0
STALLED_WRITE_TIMEOUT_SECONDS = 0.5
TOOL_PERMISSION = Permission("documents", "search")
CITED = frozenset({"answer.cited"})
RUN_SEQUENCE = [
    ("run.started", None, None),
    ("block.started", None, None),
    ("operation.authorized", "model_call:chat-model.complete", None),
    ("operation.completed", "model_call:chat-model.complete", None),
    ("effect.transitioned", "tool_call:documents.search", "intent_recorded"),
    ("effect.transitioned", "tool_call:documents.search", "authorized"),
    ("effect.transitioned", "tool_call:documents.search", "dispatched"),
    ("operation.authorized", "tool_call:documents.search", None),
    ("effect.transitioned", "tool_call:documents.search", "confirmed"),
    ("operation.completed", "tool_call:documents.search", None),
    ("verification.completed", "answer.cited", "pass"),
    ("release.decided", "release", "release"),
    ("block.completed", None, None),
    ("run.completed", None, "release"),
]
Shape = tuple[str, str | None, str | None]


class FaultyLog:
    def __init__(self, path: Path) -> None:
        self._log = JsonlAuditSink(path)
        self.before: Callable[[AuditEvent], None] = lambda event: None
        self.written: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.before(event)
        self._log.append(event)
        self.written.append(event)

    def shapes(self) -> list[Shape]:
        return [shape_of(event) for event in self.written]


def shape_of(event: AuditEvent) -> Shape:
    return (str(event.event_type), event.target, event.decision)


def failing_on(*shape: str | None) -> Callable[[AuditEvent], None]:
    def refuse(event: AuditEvent) -> None:
        if shape_of(event)[: len(shape)] == shape:
            raise OSError("disk full")

    return refuse


class Harness:
    def __init__(self, tmp_path: Path, sink: Any) -> None:
        arguments = secure_kwargs(
            tmp_path, required=CITED, permissions=(MODEL_PERMISSION, TOOL_PERMISSION)
        )
        arguments["audit"] = sink
        self.app = App.secure(**arguments)
        self.tool_calls: list[str] = []
        harness = self

        async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
            return {"text": f"hello, {request['message']}"}

        self.app.model("chat-model", echo_model)

        @self.app.check("answer.cited")
        def cited(value: Any, evidence: list[Any]) -> bool:
            return bool(evidence)

        @self.app.tool(name="documents.search", key_scope="run", key="query")
        async def search(query: str) -> list[str]:
            harness.tool_calls.append(query)
            return [f"doc:{query}"]

        @self.app.agent(requires=["answer.cited"])
        async def chat(ctx: Context, message: str) -> ReleaseResult:
            reply = await ctx.model("chat-model", {"message": message})
            sources = await ctx.tool(search, message)
            return await ctx.release({"answer": reply["text"]}, evidence=sources)

        self.chat = chat

    async def run(self, message: str) -> ReleaseResult:
        result = await self.app.arun(self.chat, principal=TEST_PRINCIPAL, message=message)
        assert isinstance(result, ReleaseResult)
        return result


def faulty(tmp_path: Path, **options: Any) -> tuple[Harness, FaultyLog, ThreadedAuditSink]:
    log = FaultyLog(tmp_path / "audit.jsonl")
    sink = ThreadedAuditSink(log, **options)
    return Harness(tmp_path, sink), log, sink


async def test_a_secure_run_records_every_step_in_order_through_an_async_sink(
    tmp_path: Path,
) -> None:
    sink = AsyncJsonlAuditSink(tmp_path / "audit.jsonl")
    harness = Harness(tmp_path, sink)
    result = await harness.run("hi")
    await sink.aclose()
    assert result.decision is ReleaseDecision.RELEASE
    assert harness.tool_calls == ["hi"]
    lines = [json.loads(line) for line in sink.path.read_text().splitlines()]
    shapes = [(r["event_type"], r.get("target"), r.get("decision")) for r in lines]
    assert shapes == [("policy.changed", "policy", None), *RUN_SEQUENCE]
    identities = {r["attributes"].get(RUN_IDENTITY_ATTRIBUTE) for r in lines[1:]}
    assert len(identities) == 1 and None not in identities
    assert services_of(harness.app.runtime).audit.write_failures == 0


async def test_a_failed_release_record_blocks_the_release_as_audit_unavailable(
    tmp_path: Path,
) -> None:
    harness, log, sink = faulty(tmp_path)
    log.before = failing_on("release.decided")
    result = await harness.run("hi")
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == AUDIT_UNAVAILABLE
    assert result.content is None
    assert "release.decided" not in [shape[0] for shape in log.shapes()]
    assert services_of(harness.app.runtime).audit.write_failures == 1
    log.before = lambda event: None
    assert (await harness.run("again")).decision is ReleaseDecision.RELEASE
    await sink.aclose()


@pytest.mark.parametrize(
    "shape",
    [
        ("effect.transitioned", "tool_call:documents.search", "intent_recorded"),
        ("effect.transitioned", "tool_call:documents.search", "authorized"),
        ("operation.authorized", "tool_call:documents.search"),
    ],
)
async def test_a_failed_record_before_dispatch_keeps_the_tool_from_running(
    tmp_path: Path, shape: tuple[str, ...]
) -> None:
    harness, log, sink = faulty(tmp_path)
    log.before = failing_on(*shape)
    with pytest.raises((AuditWriteFailed, ToolOutcomeUnconfirmed)):
        await harness.run("hi")
    assert harness.tool_calls == []
    assert "release.decided" not in [s[0] for s in log.shapes()]
    assert log.shapes()[-1][0] == "run.failed"
    await sink.aclose()


async def test_a_failed_record_after_dispatch_fails_the_run_without_a_release(
    tmp_path: Path,
) -> None:
    harness, log, sink = faulty(tmp_path)
    log.before = failing_on("effect.transitioned", "tool_call:documents.search", "confirmed")
    with pytest.raises(AuditWriteFailed, match="a transition was not recorded"):
        await harness.run("hi")
    assert harness.tool_calls == ["hi"]
    assert "release.decided" not in [s[0] for s in log.shapes()]
    await sink.aclose()


async def test_an_unrecorded_run_end_suspends_the_run(tmp_path: Path) -> None:
    harness, log, sink = faulty(tmp_path)
    log.before = failing_on("run.completed")
    with pytest.raises(AuditWriteFailed, match="run.completed"):
        await harness.run("hi")
    assert len(harness.app.runtime.suspended_runs()) == 1
    await sink.aclose()


async def test_reusing_a_suspended_run_id_is_refused_as_an_active_id(tmp_path: Path) -> None:
    from tystio.agent.sdk import RunIdActive

    harness, log, sink = faulty(tmp_path)
    log.before = failing_on("run.completed")
    with pytest.raises(AuditWriteFailed):
        await harness.app.arun(
            harness.chat, run_id="order-7", principal=TEST_PRINCIPAL, message="hi"
        )
    log.before = lambda event: None
    with pytest.raises(RunIdActive, match="abandon_suspended"):
        await harness.app.arun(
            harness.chat, run_id="order-7", principal=TEST_PRINCIPAL, message="hi"
        )
    assert harness.app.runtime.abandon_suspended("order-7")
    await sink.aclose()


async def test_a_dead_writer_thread_refuses_later_runs_before_any_tool_runs(
    tmp_path: Path,
) -> None:
    harness, log, sink = faulty(tmp_path)

    def die(event: AuditEvent) -> None:
        if str(event.event_type) == "operation.authorized":
            raise SystemExit("writer killed")

    log.before = die
    with pytest.raises(AuditWriteFailed):
        await harness.run("hi")
    assert sink.failed
    log.before = lambda event: None
    written = len(log.written)
    with pytest.raises(AuditWriteFailed, match="run.started"):
        await harness.run("again")
    assert harness.tool_calls == []
    assert len(log.written) == written


async def test_a_write_past_the_timeout_never_releases(tmp_path: Path) -> None:
    harness, log, sink = faulty(tmp_path, write_timeout=STALLED_WRITE_TIMEOUT_SECONDS)

    stalled = threading.Event()

    def stall(event: AuditEvent) -> None:
        if str(event.event_type) == "release.decided":
            stalled.wait(STALL_LIMIT_SECONDS)

    log.before = stall
    with pytest.raises(AuditWriteFailed):
        await harness.run("hi")
    assert harness.tool_calls == ["hi"]
    assert log.shapes()[-1] == ("verification.completed", "answer.cited", "pass")
    assert services_of(harness.app.runtime).audit.write_failures >= 1
    assert len(harness.app.runtime.suspended_runs()) == 1
    stalled.set()
    await sink.aclose()


async def test_a_start_record_past_the_timeout_refuses_the_run_before_any_step(
    tmp_path: Path,
) -> None:
    harness, log, sink = faulty(tmp_path, write_timeout=STALLED_WRITE_TIMEOUT_SECONDS)

    stalled = threading.Event()

    def stall_start(event: AuditEvent) -> None:
        if str(event.event_type) == "run.started":
            stalled.wait(STALL_LIMIT_SECONDS)

    log.before = stall_start
    with pytest.raises(AuditWriteFailed, match="run.started"):
        await harness.run("hi")
    stalled.set()
    await sink.aclose()
    assert harness.tool_calls == []
    assert harness.app.runtime.suspended_runs() == ()
    assert [shape[0] for shape in log.shapes()] == ["policy.changed", "run.started"]


async def test_a_closed_sink_refuses_the_next_run_at_its_start(tmp_path: Path) -> None:
    harness, log, sink = faulty(tmp_path)
    assert (await harness.run("hi")).decision is ReleaseDecision.RELEASE
    await sink.aclose()
    written = len(log.written)
    with pytest.raises(AuditWriteFailed, match="run.started"):
        await harness.run("again")
    assert harness.tool_calls == ["hi"]
    assert len(log.written) == written
    assert harness.app.runtime.suspended_runs() == ()


async def test_fifty_concurrent_runs_lose_nothing_and_keep_each_run_in_order(
    tmp_path: Path,
) -> None:
    sink = AsyncJsonlAuditSink(tmp_path / "audit.jsonl", durable=False, max_pending=8)
    harness = Harness(tmp_path, sink)
    results = await asyncio.gather(*(harness.run(f"m{number}") for number in range(50)))
    await sink.aclose()
    assert all(result.decision is ReleaseDecision.RELEASE for result in results)
    assert sorted(harness.tool_calls) == sorted(f"m{number}" for number in range(50))
    lines = [json.loads(line) for line in sink.path.read_text().splitlines()]
    by_run: dict[str, list[dict[str, Any]]] = {}
    for record in lines[1:]:
        by_run.setdefault(record["run_id"], []).append(record)
    assert len(lines) == 1 + 50 * len(RUN_SEQUENCE)
    assert len(by_run) == 50
    for records in by_run.values():
        shapes = [(r["event_type"], r.get("target"), r.get("decision")) for r in records]
        assert shapes == RUN_SEQUENCE
        assert len({r["attributes"][RUN_IDENTITY_ATTRIBUTE] for r in records}) == 1
    assert len({r["event_id"] for r in lines}) == len(lines)
    assert services_of(harness.app.runtime).audit.write_failures == 0
