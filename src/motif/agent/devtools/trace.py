from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.ext.audit_jsonl import read_audit_log

RUN_LEVEL_EVENTS = frozenset(
    {
        AuditEventType.RUN_STARTED,
        AuditEventType.RUN_COMPLETED,
        AuditEventType.RUN_FAILED,
        AuditEventType.RELEASE_DECIDED,
    }
)
RUN_NODE = "run_root"
RUN_IDENTITY = "run_identity"
PARENT_RUN = "parent_run"

ExecutionKey = tuple[str, str | None]


@dataclass(frozen=True)
class Execution:
    number: int
    run_identity: str | None
    started_at: str | None


class ExecutionAmbiguous(Exception):
    def __init__(self, run_id: str, executions: Sequence[Execution]) -> None:
        super().__init__(
            f"devtools/trace.py: trace: run '{run_id}' has {len(executions)} executions; "
            "choose one by its number or run_identity"
        )
        self.run_id = run_id
        self.executions = tuple(executions)


class ExecutionNotFound(Exception):
    def __init__(self, run_id: str, wanted: str, executions: Sequence[Execution]) -> None:
        super().__init__(
            f"devtools/trace.py: trace: run '{run_id}' has no execution '{wanted}'; "
            f"it has {len(executions)}"
        )
        self.run_id = run_id
        self.wanted = wanted
        self.executions = tuple(executions)


def choose_execution(run_id: str, executions: Sequence[Execution], wanted: str | None) -> Execution:
    if wanted is None:
        if len(executions) == 1:
            return executions[0]
        raise ExecutionAmbiguous(run_id, executions)
    for execution in executions:
        if wanted in (str(execution.number), execution.run_identity):
            return execution
    raise ExecutionNotFound(run_id, wanted, executions)


@dataclass
class _Assigned:
    keys: list[ExecutionKey] = field(default_factory=list)
    started: dict[ExecutionKey, str] = field(default_factory=dict)
    parents: dict[ExecutionKey, ExecutionKey] = field(default_factory=dict)


def _assign_executions(events: Sequence[AuditEvent]) -> _Assigned:
    assigned = _Assigned()
    current: dict[str, str] = {}
    labels: dict[ExecutionKey, str] = {}
    starts: Counter[ExecutionKey] = Counter()
    for event in events:
        identity = event.attributes.get(RUN_IDENTITY)
        started = event.event_type is AuditEventType.RUN_STARTED
        if identity is None:
            label = current.get(event.run_id)
        elif started:
            known = (event.run_id, identity)
            starts[known] += 1
            label = identity if starts[known] == 1 else f"{identity}#{starts[known]}"
            labels[known] = current[event.run_id] = label
        else:
            label = labels.get((event.run_id, identity), identity)
        key = (event.run_id, label)
        assigned.keys.append(key)
        if started or key not in assigned.started:
            assigned.started[key] = event.timestamp.isoformat()
        parent_run = event.attributes.get(PARENT_RUN)
        if started and parent_run is not None:
            assigned.parents[key] = (parent_run, current.get(parent_run))
    return assigned


def _executions(assigned: _Assigned, run_id: str) -> tuple[Execution, ...]:
    identities = list(dict.fromkeys(k[1] for k in assigned.keys if k[0] == run_id))
    return tuple(
        Execution(number, identity, assigned.started.get((run_id, identity)))
        for number, identity in enumerate(identities, start=1)
    )


def run_executions(events: Iterable[AuditEvent], run_id: str) -> tuple[Execution, ...]:
    return _executions(_assign_executions(list(events)), run_id)


def _related(assigned: _Assigned, chosen: ExecutionKey) -> set[ExecutionKey]:
    included = {chosen}
    ancestor = assigned.parents.get(chosen)
    while ancestor is not None and ancestor not in included:
        included.add(ancestor)
        ancestor = assigned.parents.get(ancestor)
    descendants = {chosen}
    grew = True
    while grew:
        grew = False
        for child, parent in assigned.parents.items():
            if parent in descendants and child not in descendants:
                descendants.add(child)
                grew = True
    return included | descendants


def execution_events(
    events: Iterable[AuditEvent], run_id: str, execution: str | None = None
) -> list[AuditEvent]:
    listed = list(events)
    assigned = _assign_executions(listed)
    executions = _executions(assigned, run_id)
    if not executions:
        return listed
    chosen = choose_execution(run_id, executions, execution)
    if len(executions) == 1:
        return listed
    included = _related(assigned, (run_id, chosen.run_identity))
    return [event for event, key in zip(listed, assigned.keys, strict=True) if key in included]


@dataclass
class TracedOperation:
    operation_id: str
    parent_operation_id: str | None = None
    events: list[AuditEvent] = field(default_factory=list)
    children: list["TracedOperation"] = field(default_factory=list)

    @property
    def node_ids(self) -> list[str]:
        return list(dict.fromkeys(e.node_id for e in self.events if e.node_id is not None))


@dataclass(frozen=True)
class RunTrace:
    run_id: str
    operations: tuple[TracedOperation, ...]
    roots: tuple[TracedOperation, ...]
    unknown_parents: tuple[tuple[str, tuple[TracedOperation, ...]], ...]
    cyclic: tuple[TracedOperation, ...]
    events_without_operation: tuple[AuditEvent, ...]
    torn_tail: bool = False
    invalid_lines: tuple[int, ...] = ()


def _reachable(starts: Iterable[TracedOperation]) -> set[str]:
    seen: set[str] = set()
    pending = list(starts)
    while pending:
        operation = pending.pop()
        seen.add(operation.operation_id)
        pending.extend(operation.children)
    return seen


def _group_operations(
    events: Iterable[AuditEvent], run_id: str
) -> tuple[dict[str, TracedOperation], list[AuditEvent]]:
    operations: dict[str, TracedOperation] = {}
    loose: list[AuditEvent] = []
    for event in events:
        if event.run_id != run_id:
            continue
        if event.operation_id is None:
            loose.append(event)
            continue
        operation = operations.setdefault(event.operation_id, TracedOperation(event.operation_id))
        operation.events.append(event)
        if operation.parent_operation_id is None and event.parent_operation_id:
            operation.parent_operation_id = event.parent_operation_id
    return operations, loose


def _link_children(
    operations: dict[str, TracedOperation],
) -> tuple[list[TracedOperation], dict[str, list[TracedOperation]]]:
    roots: list[TracedOperation] = []
    unknown: dict[str, list[TracedOperation]] = {}
    for operation in operations.values():
        parent = operation.parent_operation_id
        if parent is None:
            roots.append(operation)
        elif parent not in operations:
            unknown.setdefault(parent, []).append(operation)
        elif parent != operation.operation_id:
            operations[parent].children.append(operation)
    return roots, unknown


def build_trace(
    events: Iterable[AuditEvent],
    run_id: str,
    *,
    torn_tail: bool = False,
    invalid_lines: Sequence[int] = (),
) -> RunTrace:
    operations, loose = _group_operations(events, run_id)
    roots, unknown = _link_children(operations)
    orphaned = [operation for group in unknown.values() for operation in group]
    reachable = _reachable([*roots, *orphaned])
    return RunTrace(
        run_id=run_id,
        operations=tuple(operations.values()),
        roots=tuple(roots),
        unknown_parents=tuple((parent, tuple(group)) for parent, group in unknown.items()),
        cyclic=tuple(o for o in operations.values() if o.operation_id not in reachable),
        events_without_operation=tuple(loose),
        torn_tail=torn_tail,
        invalid_lines=tuple(invalid_lines),
    )


def trace_run(path: str | Path, run_id: str, execution: str | None = None) -> RunTrace:
    log = read_audit_log(path)
    events = execution_events(log.events, run_id, execution)
    return build_trace(events, run_id, torn_tail=log.torn_tail, invalid_lines=log.invalid_lines)


def _event_record(event: AuditEvent) -> dict[str, Any]:
    record: dict[str, Any] = {
        "event_id": event.event_id,
        "timestamp": event.timestamp.isoformat(),
        "event_type": str(event.event_type),
        "node_id": event.node_id,
        "target": event.target,
        "decision": event.decision,
        "reason_code": event.reason_code,
        "replayed": event.replayed,
    }
    if _unenforced(event):
        record["unenforced"] = True
    return record


def _operation_record(operation: TracedOperation, trail: frozenset[str]) -> dict[str, Any]:
    inner = trail | {operation.operation_id}
    return {
        "operation_id": operation.operation_id,
        "parent_operation_id": operation.parent_operation_id,
        "node_ids": operation.node_ids,
        "events": [_event_record(event) for event in operation.events],
        "children": [
            _operation_record(child, inner)
            for child in operation.children
            if child.operation_id not in inner
        ],
    }


def trace_record(trace: RunTrace) -> dict[str, Any]:
    return {
        "run_id": trace.run_id,
        "operations": [_operation_record(root, frozenset()) for root in trace.roots],
        "unknown_parents": [
            {
                "parent_operation_id": parent,
                "operations": [_operation_record(o, frozenset()) for o in group],
            }
            for parent, group in trace.unknown_parents
        ],
        "cyclic": [_operation_record(o, frozenset()) for o in trace.cyclic],
        "events_without_operation": [_event_record(e) for e in trace.events_without_operation],
        "torn_tail": trace.torn_tail,
        "invalid_lines": list(trace.invalid_lines),
    }


def _without_control_characters(text: str) -> str:
    return "".join("?" if ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F else ch for ch in text)


def _mermaid_label(*lines: str) -> str:
    text = "<br/>".join(
        _without_control_characters(line)
        .replace("&", "#amp;")
        .replace('"', "#quot;")
        .replace("<", "#lt;")
        .replace(">", "#gt;")
        for line in lines
    )
    return f'"{text}"'


def _unenforced(event: AuditEvent) -> bool:
    return event.attributes.get("enforced") == "false"


def _event_summary(event: AuditEvent) -> str:
    summary = f"{event.event_type}:{event.decision}" if event.decision else str(event.event_type)
    return f"{summary}[unenforced]" if _unenforced(event) else summary


def trace_mermaid(trace: RunTrace) -> str:
    identifiers = {o.operation_id: f"op{index}" for index, o in enumerate(trace.operations)}
    run_events = [e for e in trace.events_without_operation if e.event_type in RUN_LEVEL_EVENTS]
    loose = [e for e in trace.events_without_operation if e.event_type not in RUN_LEVEL_EVENTS]
    run_label = [f"run: {trace.run_id}"]
    if run_events:
        run_label.append(", ".join(_event_summary(e) for e in run_events))
    lines = ["flowchart TD", f"  {RUN_NODE}[{_mermaid_label(*run_label)}]"]
    for operation in trace.operations:
        label = _mermaid_label(
            operation.operation_id,
            ", ".join(operation.node_ids) or "no node_id",
            ", ".join(_event_summary(e) for e in operation.events),
        )
        lines.append(f"  {identifiers[operation.operation_id]}[{label}]")
    lines.extend(f"  {RUN_NODE} --> {identifiers[root.operation_id]}" for root in trace.roots)
    for operation in trace.operations:
        parent = operation.parent_operation_id
        if parent is not None and parent in identifiers:
            child = identifiers[operation.operation_id]
            lines.append(f"  {identifiers[parent]} --> {child}")
    for index, (parent, group) in enumerate(trace.unknown_parents):
        unknown = f"unknown{index}"
        lines.append(f"  {unknown}{{{{{_mermaid_label(f'unknown parent: {parent}')}}}}}")
        lines.append(f"  class {unknown} unknown")
        lines.extend(f"  {unknown} -.-> {identifiers[o.operation_id]}" for o in group)
    if loose:
        summary = ", ".join(_event_summary(e) for e in loose)
        lines.append(f"  loose[{_mermaid_label('no operation_id', summary)}]")
    lines.append("  classDef unknown stroke-dasharray: 4 4")
    return "\n".join(lines) + "\n"
