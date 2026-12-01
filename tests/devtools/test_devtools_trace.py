import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

import pytest

from devtools_support import CHAT_APP, ModuleWriter, module_writer
from motif.agent.devtools.app import AgentApp
from motif.agent.devtools.trace import (
    RunTrace,
    build_trace,
    trace_mermaid,
    trace_record,
    trace_run,
)
from motif.agent.sdk import AuditEvent, AuditEventType

MOMENT = datetime(2026, 1, 2, tzinfo=UTC)


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    yield from module_writer(tmp_path, monkeypatch)


@pytest.fixture
def audited(
    modules: ModuleWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ModuleType, AgentApp, Path]:
    audit = tmp_path / "audit.jsonl"
    monkeypatch.setenv("DEVTOOLS_AUDIT", str(audit))
    module = modules.load(CHAT_APP, "chat")
    app = module.audited()
    assert isinstance(app, AgentApp)
    return module, app, audit


def run_once(app: AgentApp, run_id: str, message: str) -> None:
    async def go() -> None:
        async with app.runtime.run(run_id) as context:
            await app.agents[0](context, message=message)

    asyncio.run(go())


def event(
    event_type: AuditEventType,
    operation_id: str | None = None,
    parent: str | None = None,
    *,
    run_id: str = "r1",
    node_id: str | None = None,
    decision: str | None = None,
) -> AuditEvent:
    return AuditEvent(
        event_id=f"e-{event_type}-{operation_id}",
        timestamp=MOMENT,
        event_type=event_type,
        run_id=run_id,
        node_id=node_id,
        operation_id=operation_id,
        parent_operation_id=parent,
        decision=decision,
    )


# --- from a real run ------------------------------------------------------------------------


def test_a_real_run_rebuilds_into_a_block_with_its_model_call(
    audited: tuple[ModuleType, AgentApp, Path],
) -> None:
    module, app, audit = audited
    run_once(app, "first", "hi")
    run_once(app, "second", "there")

    trace = trace_run(audit, "first")
    assert trace.run_id == "first"
    assert (trace.torn_tail, trace.invalid_lines) == (False, ())
    assert (trace.unknown_parents, trace.cyclic) == ((), ())
    [entry] = trace.roots
    assert entry.node_ids == [f"{module.__name__}.chat"]
    [block] = entry.children
    assert block.parent_operation_id == entry.operation_id
    assert block.node_ids == [f"{module.__name__}.draft"]
    assert [e.event_type for e in block.events] == [
        AuditEventType.BLOCK_STARTED,
        AuditEventType.BLOCK_COMPLETED,
    ]
    [model_call] = block.children
    assert model_call.parent_operation_id == block.operation_id
    assert {e.target for e in model_call.events} == {"model_call:chat-model.complete"}
    assert {e.run_id for o in trace.operations for e in o.events} == {"first"}
    run_level = [e.event_type for e in trace.events_without_operation]
    assert run_level[0] is AuditEventType.RUN_STARTED
    assert AuditEventType.RELEASE_DECIDED in run_level

    record = trace_record(trace)
    [root] = record["operations"]
    assert root["operation_id"] == entry.operation_id
    assert root["parent_operation_id"] is None
    assert root["events"][0]["event_type"] == "block.started"
    assert root["events"][0]["timestamp"].endswith("+00:00")
    assert root["children"][0]["children"][0]["children"] == []
    assert record["unknown_parents"] == [] and record["cyclic"] == []


def test_a_real_run_renders_as_mermaid(audited: tuple[ModuleType, AgentApp, Path]) -> None:
    module, app, audit = audited
    run_once(app, "drawn", "hi")
    text = trace_mermaid(trace_run(audit, "drawn"))
    lines = text.splitlines()
    assert text.endswith("\n")
    assert lines[0] == "flowchart TD"
    assert lines[1] == (
        '  run_root["run: drawn<br/>run.started, release.decided:release, run.completed:release"]'
    )
    entry = trace_run(audit, "drawn").roots[0]
    assert lines[2] == (
        f'  op0["{entry.operation_id}<br/>{module.__name__}.chat<br/>'
        'block.started, block.completed"]'
    )
    block = entry.children[0]
    assert lines[3] == (
        f'  op1["{block.operation_id}<br/>{module.__name__}.draft<br/>'
        'block.started, block.completed"]'
    )
    assert lines[5:] == [
        "  run_root --> op0",
        "  op0 --> op1",
        "  op1 --> op2",
        "  classDef unknown stroke-dasharray: 4 4",
    ]


# --- unusual shapes -------------------------------------------------------------------------


def test_operations_with_unknown_parents_are_kept() -> None:
    trace = build_trace(
        [
            event(AuditEventType.BLOCK_STARTED, "a", "gone", node_id="n.a"),
            event(AuditEventType.BLOCK_COMPLETED, "a", "other", node_id="n.a"),
            event(AuditEventType.OPERATION_COMPLETED, "b", "gone"),
            event(AuditEventType.OPERATION_COMPLETED, "c", "a"),
        ],
        "r1",
    )
    assert trace.roots == ()
    assert [
        (parent, [o.operation_id for o in group]) for parent, group in trace.unknown_parents
    ] == [("gone", ["a", "b"])]
    assert trace.cyclic == ()
    record = trace_record(trace)
    assert record["unknown_parents"][0]["parent_operation_id"] == "gone"
    first = record["unknown_parents"][0]["operations"][0]
    assert first["parent_operation_id"] == "gone"
    assert [child["operation_id"] for child in first["children"]] == ["c"]
    assert first["node_ids"] == ["n.a"]

    lines = trace_mermaid(trace).splitlines()
    assert '  unknown0{{"unknown parent: gone"}}' in lines
    assert "  class unknown0 unknown" in lines
    assert "  unknown0 -.-> op0" in lines and "  unknown0 -.-> op1" in lines
    assert "  op0 --> op2" in lines
    assert '  op1["b<br/>no node_id<br/>operation.completed"]' in lines


def test_a_parent_cycle_is_reported_and_not_followed_forever() -> None:
    trace = build_trace(
        [
            event(AuditEventType.OPERATION_COMPLETED, "x", "y"),
            event(AuditEventType.OPERATION_COMPLETED, "y", "x"),
            event(AuditEventType.OPERATION_COMPLETED, "self", "self"),
        ],
        "r1",
    )
    assert trace.roots == () and trace.unknown_parents == ()
    assert sorted(o.operation_id for o in trace.cyclic) == ["self", "x", "y"]
    record = trace_record(trace)
    by_id = {entry["operation_id"]: entry for entry in record["cyclic"]}
    assert [child["operation_id"] for child in by_id["x"]["children"]] == ["y"]
    assert by_id["x"]["children"][0]["children"] == []
    assert by_id["self"]["children"] == []


def test_events_without_an_operation_are_split_into_run_and_loose_events() -> None:
    trace = build_trace(
        [
            event(AuditEventType.RUN_STARTED),
            event(AuditEventType.POLICY_CHANGED),
            event(AuditEventType.EFFECT_TRANSITIONED, decision="confirmed"),
            event(AuditEventType.RUN_FAILED, decision="error"),
            event(AuditEventType.RUN_STARTED, run_id="other"),
        ],
        "r1",
        torn_tail=True,
        invalid_lines=[3, 5],
    )
    assert trace.operations == ()
    assert len(trace.events_without_operation) == 4
    record = trace_record(trace)
    assert record["operations"] == []
    assert [e["event_type"] for e in record["events_without_operation"]] == [
        "run.started",
        "policy.changed",
        "effect.transitioned",
        "run.failed",
    ]
    assert (record["torn_tail"], record["invalid_lines"]) == (True, [3, 5])
    assert trace_mermaid(trace).splitlines() == [
        "flowchart TD",
        '  run_root["run: r1<br/>run.started, run.failed:error"]',
        '  loose["no operation_id<br/>policy.changed, effect.transitioned:confirmed"]',
        "  classDef unknown stroke-dasharray: 4 4",
    ]


def test_an_empty_trace_draws_only_the_run() -> None:
    trace = build_trace([], "nothing")
    assert trace == RunTrace("nothing", (), (), (), (), ())
    assert trace_mermaid(trace) == (
        'flowchart TD\n  run_root["run: nothing"]\n  classDef unknown stroke-dasharray: 4 4\n'
    )


def test_mermaid_labels_escape_markup_and_control_characters() -> None:
    run_id = 'run "<x>"'
    trace = build_trace(
        [event(AuditEventType.OPERATION_COMPLETED, 'op<"&>\x07\x9f', node_id="n", run_id=run_id)],
        run_id,
    )
    lines = trace_mermaid(trace).splitlines()
    assert lines[1] == '  run_root["run: run #quot;#lt;x#gt;#quot;"]'
    assert lines[2] == '  op0["op#lt;#quot;#amp;#gt;??<br/>n<br/>operation.completed"]'
