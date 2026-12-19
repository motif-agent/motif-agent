from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from tystio.agent.ext.audit.jsonl import read_audit_log
from tystio.agent.kernel.audit import AuditEvent, AuditEventType

MODULE = "devtools/trace.py"

EVENT_RUN_IDENTITY = "run_identity"
EVENT_PARENT_RUN = "parent_run"

ExecutionKey = tuple[str, str | None]


@dataclass(frozen=True)
class Execution:
    number: int
    run_identity: str | None
    started_at: str | None


class ExecutionAmbiguous(Exception):
    def __init__(self, run_id: str, executions: Sequence[Execution]) -> None:
        super().__init__(
            f"{MODULE}: trace: run '{run_id}' has {len(executions)} executions; "
            "choose one by its number or run_identity"
        )
        self.run_id = run_id
        self.executions = tuple(executions)


class ExecutionNotFound(Exception):
    def __init__(self, run_id: str, wanted: str, executions: Sequence[Execution]) -> None:
        super().__init__(
            f"{MODULE}: trace: run '{run_id}' has no execution '{wanted}'; it has {len(executions)}"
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
    current: dict[str, str] = field(default_factory=dict)
    labels: dict[ExecutionKey, str] = field(default_factory=dict)
    starts: Counter[ExecutionKey] = field(default_factory=Counter)

    def label_of(self, event: AuditEvent, *, started: bool) -> str | None:
        identity = event.attributes.get(EVENT_RUN_IDENTITY)
        if identity is None:
            return self.current.get(event.run_id)
        known = (event.run_id, identity)
        if not started:
            return self.labels.get(known, identity)
        self.starts[known] += 1
        count = self.starts[known]
        label = identity if count == 1 else f"{identity}#{count}"
        self.labels[known] = self.current[event.run_id] = label
        return label


def _assign_executions(events: Sequence[AuditEvent]) -> _Assigned:
    assigned = _Assigned()
    for event in events:
        started = event.event_type is AuditEventType.RUN_STARTED
        key = (event.run_id, assigned.label_of(event, started=started))
        assigned.keys.append(key)
        if started or key not in assigned.started:
            assigned.started[key] = event.timestamp.isoformat()
        parent_run = event.attributes.get(EVENT_PARENT_RUN)
        if started and parent_run is not None:
            assigned.parents[key] = (parent_run, assigned.current.get(parent_run))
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


__all__ = [
    "Execution",
    "ExecutionAmbiguous",
    "ExecutionNotFound",
    "RunTrace",
    "TracedOperation",
    "build_trace",
    "choose_execution",
    "execution_events",
    "run_executions",
    "trace_run",
]
