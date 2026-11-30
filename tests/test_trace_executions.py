import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app_support import Recorded
from motif.agent import App
from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.devtools.audit_spans import audit_span_trace, trace_audit_as_spans
from motif.agent.devtools.cli import main
from motif.agent.devtools.span_trace import SpanNode, span_trace_tree, trace_spans
from motif.agent.devtools.trace import (
    ExecutionAmbiguous,
    ExecutionNotFound,
    run_executions,
    trace_run,
)
from motif.agent.ext.audit_jsonl import JsonlAuditSink, read_audit_log
from motif.agent.sdk import Context, ReleaseResult
from motif.agent.sdk.audit import AuditEmitter, AuditWriteFailed
from motif.agent.sdk.runtime import wall_clock
from test_trace_fallback import record_both

RUN_IDENTITY = "run_identity"


def recorded_app(directory: Path) -> App:
    return App.development(audit=directory / "audit.jsonl", banner=False, summary=False)


def run_twice(directory: Path) -> tuple[Path, Path]:
    app = recorded_app(directory)

    @app.agent
    async def worker(ctx: Context, n: int) -> ReleaseResult:
        return await ctx.release({"n": n})

    @app.agent(delegates_to=[worker])
    async def boss(ctx: Context, n: int) -> ReleaseResult:
        await ctx.delegate(worker, n)
        return await ctx.release({"boss": n})

    async def go() -> None:
        await app.arun(boss, run_id="dup", n=1)
        await app.arun(boss, run_id="dup", n=2)
        await app.arun(boss, run_id="once", n=3)

    asyncio.run(go())
    return directory / "spans.jsonl", directory / "audit.jsonl"


def walk(node: SpanNode) -> list[SpanNode]:
    return [node, *(found for child in node.children for found in walk(child))]


def identities(nodes: list[SpanNode]) -> set[Any]:
    return {node.attributes.get("agent.attr.run_identity") for node in nodes}


def without_identity(events: Sequence[AuditEvent], *, keep_run_events: bool) -> list[AuditEvent]:
    run_events = {
        AuditEventType.RUN_STARTED,
        AuditEventType.RUN_COMPLETED,
        AuditEventType.RUN_FAILED,
    }
    return [
        event
        if keep_run_events and event.event_type in run_events
        else replace(
            event, attributes={k: v for k, v in event.attributes.items() if k != RUN_IDENTITY}
        )
        for event in events
    ]


def write_log(path: Path, events: list[AuditEvent]) -> Path:
    sink = JsonlAuditSink(path)
    for event in events:
        sink.append(event)
    return path


async def test_every_event_of_a_run_carries_its_run_identity() -> None:
    recorded = Recorded()
    app = App.development(audit=recorded, banner=False, summary=False, trace=None)

    @app.tool(name="notes.save", key="note", key_scope="run")
    async def save(note: str) -> str:
        return note

    @app.check("note.ok")
    def note_ok(value: Any, evidence: Any) -> bool:
        return True

    @app.agent(requires=["note.ok"])
    async def worker(ctx: Context, note: str) -> ReleaseResult:
        return await ctx.release({"saved": await ctx.tool(save, note)})

    @app.agent(delegates_to=[worker])
    async def boss(ctx: Context, note: str) -> ReleaseResult:
        await ctx.delegate(worker, note)
        return await ctx.release({"saved": await ctx.tool(save, note)})

    await app.arun(boss, run_id="demo", note="first")
    await app.arun(boss, run_id="demo", note="second")
    by_run: dict[str, list[str | None]] = {}
    for event in recorded.events:
        if event.run_id != "runtime":
            by_run.setdefault(event.run_id, []).append(event.attributes.get(RUN_IDENTITY))
    assert set(by_run) == {"demo", "demo/worker.1"}
    assert all(None not in found for found in by_run.values())
    assert len(set(by_run["demo"])) == 2
    assert len(set(by_run["demo/worker.1"])) == 2
    assert not set(by_run["demo"]) & set(by_run["demo/worker.1"])
    kinds = {e.event_type for e in recorded.events if e.run_id == "demo"}
    assert AuditEventType.EFFECT_TRANSITIONED in kinds
    assert AuditEventType.OPERATION_AUTHORIZED in kinds
    child_kinds = {e.event_type for e in recorded.events if e.run_id == "demo/worker.1"}
    assert AuditEventType.VERIFICATION_COMPLETED in child_kinds
    assert app.runtime.audit._run_identities == {}


def test_a_run_whose_start_or_end_was_not_recorded_is_not_tracked() -> None:
    class Sink:
        def __init__(self) -> None:
            self.failing = True
            self.events: list[AuditEvent] = []

        def append(self, event: AuditEvent) -> None:
            if self.failing:
                raise OSError("disk full")
            self.events.append(event)

    sink = Sink()
    emitter = AuditEmitter(sink=sink, clock=wall_clock, fail_closed=True, policy_version="policy-1")
    identity = {RUN_IDENTITY: "20260101T000000.000000Z_lost_1"}
    with pytest.raises(AuditWriteFailed):
        emitter.emit(AuditEventType.RUN_STARTED, "lost", attributes=identity)
    assert emitter._run_identities == {}
    sink.failing = False
    emitter.emit(AuditEventType.RUN_STARTED, "lost", attributes=identity)
    emitter.emit(AuditEventType.OPERATION_COMPLETED, "lost", operation_id="op-1")
    emitter.emit(AuditEventType.OPERATION_COMPLETED, "other", operation_id="op-2")
    assert sink.events[1].attributes == identity
    assert sink.events[2].attributes == {}
    sink.failing = True
    with pytest.raises(AuditWriteFailed):
        emitter.emit(AuditEventType.RUN_COMPLETED, "lost", attributes=identity)
    assert emitter._run_identities == {}


def test_two_executions_of_one_run_id_are_listed_instead_of_merged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = run_twice(tmp_path)
    for source in (["--spans", str(spans)], ["--audit", str(audit)]):
        for style in ("tree", "json", "mermaid"):
            code = main(["trace", *source, "--run", "dup", "--format", style])
            captured = capsys.readouterr()
            assert code == 2
            assert captured.out == ""
            lines = captured.err.splitlines()
            assert lines[0].startswith("devtools/cli.py: trace: run 'dup' has 2 executions in the ")
            assert lines[0].endswith("choose one with --execution <number or run_identity>")
            assert [line.split()[0] for line in lines[1:]] == ["1", "2"]
            assert all("_dup_" in line and " started " in line for line in lines[1:])


def test_an_execution_is_chosen_by_number_or_by_run_identity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = run_twice(tmp_path)
    listed = run_executions(read_audit_log(audit).events, "dup")
    assert [e.number for e in listed] == [1, 2]
    for source in (["--spans", str(spans)], ["--audit", str(audit)]):
        shown: list[str] = []
        for chosen in ("1", "2", listed[1].run_identity or ""):
            arguments = ["trace", *source, "--run", "dup", "--format", "tree"]
            assert main([*arguments, "--execution", chosen]) == 0
            captured = capsys.readouterr()
            assert captured.err == ""
            shown.append(captured.out)
            assert captured.out.count("run dup [OK]") == 1
            assert captured.out.count("run dup/worker.1 [OK]") == 1
        assert shown[1] == shown[2]


def test_a_chosen_execution_holds_only_its_own_spans_and_child_runs(tmp_path: Path) -> None:
    spans, audit = run_twice(tmp_path)
    listed = run_executions(read_audit_log(audit).events, "dup")
    for number, execution in enumerate(listed, start=1):
        for trace in (
            trace_spans(spans, "dup", str(number)),
            trace_audit_as_spans(audit, "dup", str(number)),
        ):
            assert len(trace.roots) == 1 and trace.orphans == ()
            nodes = walk(trace.roots[0])
            assert trace.span_count == len(nodes) == 5
            own = [n for n in nodes if n.run_id == "dup"]
            child = [n for n in nodes if n.run_id == "dup/worker.1"]
            assert identities(own) == {execution.run_identity}
            assert len(identities(child)) == 1 and len(child) == 2
    first = trace_spans(spans, "dup", "1").roots[0]
    second = trace_spans(spans, "dup", "2").roots[0]
    assert not {n.span_id for n in walk(first)} & {n.span_id for n in walk(second)}


def test_the_operation_tree_of_a_chosen_execution_is_not_merged(tmp_path: Path) -> None:
    _, audit = run_twice(tmp_path)
    with pytest.raises(ExecutionAmbiguous) as ambiguous:
        trace_run(audit, "dup")
    assert len(ambiguous.value.executions) == 2
    first, second = trace_run(audit, "dup", "1"), trace_run(audit, "dup", "2")
    assert len(first.roots) == len(second.roots) == 1
    assert first.roots[0].operation_id != second.roots[0].operation_id
    assert (
        len(first.operations) == len(second.operations) == len(trace_run(audit, "once").operations)
    )


def test_an_unknown_execution_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = run_twice(tmp_path)
    with pytest.raises(ExecutionNotFound):
        trace_run(audit, "dup", "3")
    for source in (["--spans", str(spans)], ["--audit", str(audit)]):
        assert main(["trace", *source, "--run", "dup", "--execution", "3"]) == 2
        err = capsys.readouterr().err
        assert err.startswith("devtools/cli.py: trace: --execution: run 'dup' has no execution '3'")
        assert len(err.splitlines()) == 3
        assert main(["trace", *source, "--run", "once", "--execution", "2"]) == 2
        assert "has no execution '2'" in capsys.readouterr().err


def test_a_single_execution_prints_the_same_with_and_without_the_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = run_twice(tmp_path)
    for source in (["--spans", str(spans)], ["--audit", str(audit)]):
        for style in ("tree", "json", "mermaid"):
            arguments = ["trace", *source, "--run", "once", "--format", style]
            assert main(arguments) == 0
            plain = capsys.readouterr()
            assert main([*arguments, "--execution", "1"]) == 0
            chosen = capsys.readouterr()
            assert plain.out == chosen.out and plain.out
            assert plain.err == chosen.err == ""


def test_a_child_run_of_a_repeated_run_is_chosen_the_same_way(tmp_path: Path) -> None:
    spans, audit = run_twice(tmp_path)
    for trace in (
        trace_spans(spans, "dup/worker.1", "2"),
        trace_audit_as_spans(audit, "dup/worker.1", "2"),
    ):
        assert [root.run_id for root in trace.roots] == ["dup/worker.1"]
        assert len(walk(trace.roots[0])) == 2
    with pytest.raises(ExecutionAmbiguous):
        trace_spans(spans, "dup/worker.1")


def test_executions_with_the_same_run_identity_text_are_still_separate(tmp_path: Path) -> None:
    spans, audit = tmp_path / "spans.jsonl", tmp_path / "audit.jsonl"
    record_both(spans, audit, "demo")
    record_both(spans, audit, "demo")
    listed = run_executions(read_audit_log(audit).events, "demo")
    assert len(listed) == 2
    assert listed[1].run_identity == f"{listed[0].run_identity}#2"
    single = tmp_path / "single"
    single.mkdir()
    record_both(single / "spans.jsonl", single / "audit.jsonl", "demo")
    expected = span_trace_tree(trace_audit_as_spans(single / "audit.jsonl", "demo"))
    for chosen in ("1", "2", listed[1].run_identity):
        assert span_trace_tree(trace_audit_as_spans(audit, "demo", chosen)) == expected
    for chosen in ("1", "2", listed[1].run_identity):
        assert span_trace_tree(trace_spans(spans, "demo", chosen)) == expected
    with pytest.raises(ExecutionAmbiguous):
        trace_spans(spans, "demo")


def test_a_log_with_the_identity_only_on_run_events_is_split_by_position(tmp_path: Path) -> None:
    _, audit = run_twice(tmp_path)
    events = without_identity(read_audit_log(audit).events, keep_run_events=True)
    older = write_log(tmp_path / "older.jsonl", events)
    assert len(run_executions(events, "dup")) == 2
    with pytest.raises(ExecutionAmbiguous):
        trace_run(older, "dup")
    for number in ("1", "2"):
        assert span_trace_tree(trace_audit_as_spans(older, "dup", number)) == span_trace_tree(
            trace_audit_as_spans(audit, "dup", number)
        )


def test_a_log_without_any_run_identity_is_read_as_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, audit = run_twice(tmp_path)
    events = without_identity(read_audit_log(audit).events, keep_run_events=False)
    oldest = write_log(tmp_path / "oldest.jsonl", events)
    assert [e.run_identity for e in run_executions(events, "dup")] == [None]
    merged = trace_run(oldest, "dup")
    assert len(merged.roots) == 2
    assert len(audit_span_trace(events, "dup").roots) == 1
    assert main(["trace", "--audit", str(oldest), "--run", "dup"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert len(json.loads(captured.out)["operations"]) == 2


def test_a_child_run_span_parented_in_another_run_is_nested_and_traceable(tmp_path: Path) -> None:
    spans, _ = run_twice(tmp_path)
    tree = span_trace_tree(trace_spans(spans, "once"))
    assert "run once/worker.1 [OK] parent_run=once" in tree
    alone = trace_spans(spans, "once/worker.1")
    assert [root.run_id for root in alone.roots] == ["once/worker.1"]
    assert alone.orphans == ()
