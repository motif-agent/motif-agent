from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC
from pathlib import Path
from typing import Any

from tystio.agent.devtools.span_trace import (
    ERROR_STATUS,
    OK_STATUS,
    UNSET_STATUS,
    SpanNode,
    SpanRead,
    SpanTrace,
    build_span_trace,
)
from tystio.agent.devtools.trace import RunTrace, TracedOperation, build_trace, execution_events
from tystio.agent.ext.audit.jsonl import read_audit_log
from tystio.agent.ext.integrations.otel.mapping import (
    ATTRIBUTE_PREFIX,
    CHILD_RUN_EVENT_ATTRIBUTE,
    END_SPAN_NAMES,
    RUN_EVENTS,
    RUN_SPAN,
    RUN_UNIT,
    START_SPAN_NAMES,
    TYSTIO_PARENT_RUN,
    TYSTIO_PREFIX,
    TYSTIO_RUN_ID,
    TYSTIO_UNIT,
    UNFINISHED,
    error_description,
    is_error_outcome,
    release_attributes,
    span_attributes,
    span_family,
    span_name,
    tystio_attributes,
)
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk.audit.emitter import RUN_END_EVENTS


def _stamp(event: AuditEvent) -> str:
    return event.timestamp.astimezone(UTC).isoformat()


def _first_of(events: Iterable[AuditEvent], types: Iterable[AuditEventType]) -> AuditEvent | None:
    wanted = frozenset(types)
    return next((e for e in events if e.event_type in wanted), None)


def _last_of(events: Iterable[AuditEvent], types: Iterable[AuditEventType]) -> AuditEvent | None:
    wanted = frozenset(types)
    return next((e for e in reversed(list(events)) if e.event_type in wanted), None)


def _apply(attributes: dict[str, Any], event: AuditEvent | None) -> None:
    if event is not None:
        attributes.update(span_attributes(event))
        attributes.update(tystio_attributes(event))


def _outcome(
    end: AuditEvent | None, *, finished_run: bool
) -> tuple[str, str | None, dict[str, Any]]:
    if end is not None:
        if is_error_outcome(end):
            return ERROR_STATUS, error_description(end), {}
        return OK_STATUS, None, {}
    if finished_run:
        return ERROR_STATUS, UNFINISHED, {f"{ATTRIBUTE_PREFIX}{UNFINISHED}": True}
    return UNSET_STATUS, None, {}


def _run_node(trace: RunTrace, trace_id: str) -> SpanNode:
    loose = trace.events_without_operation
    start = _first_of(loose, [AuditEventType.RUN_STARTED])
    end = _last_of(loose, RUN_END_EVENTS)
    attributes: dict[str, Any] = {TYSTIO_RUN_ID: trace.run_id, TYSTIO_UNIT: RUN_UNIT}
    _apply(attributes, start)
    _apply(attributes, end)
    status, description, extra = _outcome(end, finished_run=False)
    attributes.update(extra)
    named = end or start
    opened = start or min(_all_events(trace), key=_stamp)
    return SpanNode(
        name=RUN_SPAN if named is None else span_name(RUN_SPAN, named),
        trace_id=trace_id,
        span_id=f"run:{trace.run_id}",
        parent_id=None,
        start_time=_stamp(opened),
        end_time=_stamp(end) if end is not None else "",
        status=status,
        description=description,
        attributes=attributes,
        events=(),
        links=(),
    )


def _all_events(trace: RunTrace) -> list[AuditEvent]:
    events = list(trace.events_without_operation)
    for operation in trace.operations:
        events.extend(operation.events)
    return events


def _operation_node(
    operation: TracedOperation,
    trace: RunTrace,
    trace_id: str,
    *,
    finished_run: bool,
    cyclic: frozenset[str],
) -> SpanNode | None:
    start = _first_of(operation.events, [t for t in START_SPAN_NAMES if t not in RUN_EVENTS])
    end = _first_of(operation.events, [t for t in END_SPAN_NAMES if t not in RUN_EVENTS])
    named = end or start
    if named is None:
        return None
    attributes: dict[str, Any] = {}
    _apply(attributes, start)
    _apply(attributes, end)
    status, description, extra = _outcome(end, finished_run=finished_run)
    attributes.update(extra)
    family = span_family(named)
    if operation.operation_id in cyclic:
        parent: str | None = None
    elif operation.parent_operation_id is None:
        parent = f"run:{trace.run_id}"
    else:
        parent = operation.parent_operation_id
    opened = start or named
    return SpanNode(
        name=span_name(family, named) if family is not None else str(named.event_type),
        trace_id=trace_id,
        span_id=operation.operation_id,
        parent_id=parent,
        start_time=_stamp(opened),
        end_time=_stamp(end) if end is not None else "",
        status=status,
        description=description,
        attributes=attributes,
        events=(),
        links=(),
    )


def _annotations(trace: RunTrace) -> list[AuditEvent]:
    spanning = set(START_SPAN_NAMES) | set(END_SPAN_NAMES)
    found = [e for e in trace.events_without_operation if e.event_type not in spanning]
    for operation in trace.operations:
        found.extend(e for e in operation.events if e.event_type not in spanning)
    return sorted(found, key=_stamp)


def _annotate(root: SpanNode, owners: Mapping[str, SpanNode], events: Iterable[AuditEvent]) -> None:
    recorded: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    nodes = {root.span_id: root, **owners}
    for event in events:
        release = event.event_type is AuditEventType.RELEASE_DECIDED
        candidates = (
            (event.parent_operation_id,)
            if release
            else (event.operation_id, event.parent_operation_id)
        )
        owner = next((owners[c] for c in candidates if c is not None and c in owners), root)
        values = release_attributes(event) if release else span_attributes(event)
        recorded[owner.span_id].append({"name": str(event.event_type), "attributes": values})
        if release:
            summary = {
                k.replace(TYSTIO_PREFIX, f"{TYSTIO_PREFIX}release_"): v
                for k, v in values.items()
                if k.startswith(TYSTIO_PREFIX)
            }
            owner.attributes.update(summary)
            root.attributes.update(summary)
    for span_id, items in recorded.items():
        owner = nodes[span_id]
        owner.events = (*owner.events, *items)


def run_span_nodes(trace: RunTrace) -> list[SpanNode]:
    events = _all_events(trace)
    if not events:
        return []
    trace_id = next((e.trace_id for e in events if e.trace_id), trace.run_id)
    root = _run_node(trace, trace_id)
    finished = _first_of(trace.events_without_operation, RUN_END_EVENTS) is not None
    cyclic = frozenset(o.operation_id for o in trace.cyclic)
    nodes = [
        node
        for operation in trace.operations
        if (
            node := _operation_node(
                operation, trace, trace_id, finished_run=finished, cyclic=cyclic
            )
        )
        is not None
    ]
    owners = {node.span_id: node for node in nodes}
    _annotate(root, owners, _annotations(trace))
    return [root, *nodes]


def _link_child_runs(nodes: Sequence[SpanNode]) -> None:
    delegates = {
        node.attributes[CHILD_RUN_EVENT_ATTRIBUTE]: node
        for node in nodes
        if isinstance(node.attributes.get(CHILD_RUN_EVENT_ATTRIBUTE), str)
    }
    roots = {node.run_id: node for node in nodes if node.unit == RUN_UNIT}
    for node in nodes:
        parent_run = node.attributes.get(TYSTIO_PARENT_RUN)
        if node.unit != RUN_UNIT or not isinstance(parent_run, str):
            continue
        target = delegates.get(node.run_id or "") or roots.get(parent_run)
        if target is not None:
            node.links = ((target.trace_id, target.span_id),)


def audit_span_trace(
    events: Iterable[AuditEvent],
    run_id: str,
    *,
    torn_tail: bool = False,
    invalid_lines: Sequence[int] = (),
    execution: str | None = None,
) -> SpanTrace:
    by_run: dict[str, list[AuditEvent]] = defaultdict(list)
    for event in execution_events(events, run_id, execution):
        by_run[event.run_id].append(event)
    nodes: list[SpanNode] = []
    for name, group in by_run.items():
        nodes.extend(run_span_nodes(build_trace(group, name)))
    _link_child_runs(nodes)
    read = SpanRead(tuple(nodes), torn_tail, tuple(invalid_lines))
    return build_span_trace(read, run_id)


def trace_audit_as_spans(path: str | Path, run_id: str, execution: str | None = None) -> SpanTrace:
    log = read_audit_log(path)
    return audit_span_trace(
        log.events,
        run_id,
        torn_tail=log.torn_tail,
        invalid_lines=log.invalid_lines,
        execution=execution,
    )


__all__ = ["audit_span_trace", "trace_audit_as_spans"]
