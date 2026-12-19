from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from tystio.agent.devtools.trace import Execution, choose_execution
from tystio.agent.ext.integrations.otel.mapping import (
    CHILD_RUN_EVENT_ATTRIBUTE,
    RUN_IDENTITY_EVENT_ATTRIBUTE,
    RUN_UNIT,
    TYSTIO_PARENT_RUN,
    TYSTIO_PREFIX,
    TYSTIO_RUN_ID,
    TYSTIO_UNIT,
    VERIFICATION_UNIT,
)
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.digest import strict_json

MODULE = "devtools/span_trace.py"

RELEASE_EVENT = str(AuditEventType.RELEASE_DECIDED)
OK_STATUS = "OK"
ERROR_STATUS = "ERROR"
UNSET_STATUS = "UNSET"
LINE_END = b"\n"
MAX_NESTED_RUNS = 64
MAX_SPAN_FILE_BYTES = 256 * 1024 * 1024
MAX_RECORD_DEPTH = 256


class SpanFileUnavailable(Exception): ...


@dataclass
class SpanNode:
    name: str
    trace_id: str
    span_id: str
    parent_id: str | None
    start_time: str
    status: str
    description: str | None
    attributes: dict[str, Any]
    events: tuple[Mapping[str, Any], ...]
    links: tuple[tuple[str, str], ...]
    cross_run: bool = False
    end_time: str = ""
    children: list["SpanNode"] = field(default_factory=list)

    @property
    def unit(self) -> str | None:
        value = self.attributes.get(TYSTIO_UNIT)
        return value if isinstance(value, str) else None

    @property
    def run_id(self) -> str | None:
        value = self.attributes.get(TYSTIO_RUN_ID)
        return value if isinstance(value, str) else None

    @property
    def duration_ms(self) -> float | None:
        try:
            start = datetime.fromisoformat(self.start_time)
            end = datetime.fromisoformat(self.end_time)
            seconds = (end - start).total_seconds()
        except (ValueError, TypeError):
            return None
        return round(seconds * 1000, 3) if seconds >= 0 else None

    @property
    def failed(self) -> bool:
        return self.status == ERROR_STATUS

    def releases(self) -> list[Mapping[str, Any]]:
        return [
            _mapping(e.get("attributes")) for e in self.events if e.get("name") == RELEASE_EVENT
        ]


@dataclass(frozen=True)
class SpanRead:
    spans: tuple[SpanNode, ...]
    torn_tail: bool
    invalid_lines: tuple[int, ...]


@dataclass(frozen=True)
class SpanTrace:
    run_id: str
    roots: tuple[SpanNode, ...]
    orphans: tuple[SpanNode, ...]
    span_count: int
    torn_tail: bool = False
    invalid_lines: tuple[int, ...] = ()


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


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _mapping(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _listed(value: object) -> list[Any] | None:
    """A missing or null field reads as empty; anything but a list makes the line invalid."""
    if value is None:
        return []
    return value if isinstance(value, list) else None


def _node(record: object) -> SpanNode | None:
    if not isinstance(record, dict):
        return None
    context = record.get("context")
    name = record.get("name")
    attributes = record.get("attributes", {})
    status = record.get("status") or {}
    if not (isinstance(context, dict) and isinstance(name, str) and isinstance(attributes, dict)):
        return None
    trace_id, span_id = _text(context.get("trace_id")), _text(context.get("span_id"))
    if trace_id is None or span_id is None or not isinstance(status, dict):
        return None
    listed_links, events = _listed(record.get("links")), _listed(record.get("events"))
    if listed_links is None or events is None:
        return None
    links = tuple(
        (str(link["context"]["trace_id"]), str(link["context"]["span_id"]))
        for link in listed_links
        if isinstance(link, dict)
        and isinstance(link.get("context"), dict)
        and "trace_id" in link["context"]
        and "span_id" in link["context"]
    )
    return SpanNode(
        name=name,
        trace_id=trace_id,
        span_id=span_id,
        parent_id=_text(record.get("parent_id")),
        start_time=_text(record.get("start_time")) or "",
        end_time=_text(record.get("end_time")) or "",
        status=_text(status.get("status_code")) or UNSET_STATUS,
        description=_text(status.get("description")),
        attributes=attributes,
        events=tuple(e for e in events if isinstance(e, dict)),
        links=links,
    )


def _parse(line: bytes) -> SpanNode | None:
    try:
        return _node(strict_json(line))
    except (ValueError, RecursionError):
        return None


def _span_bytes(span_path: Path, limit: int) -> bytes:
    try:
        with span_path.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError as error:
        raise SpanFileUnavailable(f"{MODULE}: read_spans: {span_path}: {error}") from error
    if len(data) > limit:
        raise SpanFileUnavailable(
            f"{MODULE}: read_spans: {span_path}: larger than {limit} bytes; "
            "rotate the span file or trace from the audit log"
        )
    return data


def read_spans(path: str | Path, *, max_bytes: int = MAX_SPAN_FILE_BYTES) -> SpanRead:
    """Spans of a JSON-lines file no larger than ``max_bytes``."""
    span_path = Path(path)
    data = _span_bytes(span_path, max_bytes)
    lines = data.split(LINE_END)
    tail = lines.pop()
    spans: list[SpanNode] = []
    invalid: list[int] = []
    for number, line in enumerate(lines, start=1):
        node = _parse(line)
        if node is None:
            invalid.append(number)
        else:
            spans.append(node)
    torn_tail = False
    if tail:
        node = _parse(tail)
        if node is None:
            torn_tail = True
        else:
            spans.append(node)
    return SpanRead(tuple(spans), torn_tail, tuple(invalid))


def _attach(nodes: Sequence[SpanNode]) -> tuple[list[SpanNode], list[SpanNode]]:
    by_id = {node.span_id: node for node in nodes}
    roots: list[SpanNode] = []
    orphans: list[SpanNode] = []
    for node in sorted(nodes, key=lambda n: n.start_time):
        parent = by_id.get(node.parent_id) if node.parent_id else None
        if parent is not None and parent is not node:
            parent.children.append(node)
        elif node.unit == RUN_UNIT:
            roots.append(node)
        else:
            orphans.append(node)
    return roots, orphans


def _walk(node: SpanNode) -> Iterator[SpanNode]:
    """Depth first, parent before children, without recursion: a span tree may be deep."""
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _delegate_for(root: SpanNode, child_run: str) -> SpanNode | None:
    return next(
        (n for n in _walk(root) if n.attributes.get(CHILD_RUN_EVENT_ATTRIBUTE) == child_run),
        None,
    )


def _started_under(root: SpanNode, child: SpanNode) -> bool:
    referred = {child.parent_id, *(span_id for _, span_id in child.links)} - {None}
    if referred:
        return any(node.span_id in referred for node in _walk(root))
    if child.start_time < root.start_time:
        return False
    return not root.end_time or child.start_time <= root.end_time


def _nest_child_runs(
    roots: list[SpanNode],
    runs: Mapping[str, list[SpanNode]],
    seen: set[str],
    depth: int,
    *,
    one_execution: bool = False,
) -> None:
    if depth >= MAX_NESTED_RUNS:
        return
    for root in list(roots):
        for child_id, child_roots in runs.items():
            if child_id in seen:
                continue
            if not any(c.attributes.get(TYSTIO_PARENT_RUN) == root.run_id for c in child_roots):
                continue
            if one_execution:
                child_roots = [c for c in child_roots if _started_under(root, c)]
                if not child_roots:
                    continue
            seen.add(child_id)
            for child in child_roots:
                child.cross_run = True
                owner = _delegate_for(root, child_id) or root
                owner.children.append(child)
            _nest_child_runs(child_roots, runs, seen, depth + 1, one_execution=one_execution)


def _identity(node: SpanNode) -> str | None:
    return _text(node.attributes.get(RUN_IDENTITY_EVENT_ATTRIBUTE))


def span_executions(roots: Sequence[SpanNode]) -> tuple[Execution, ...]:
    seen: Counter[str] = Counter()
    executions: list[Execution] = []
    for number, root in enumerate(roots, start=1):
        identity = _identity(root)
        if identity is not None:
            seen[identity] += 1
            if seen[identity] > 1:
                identity = f"{identity}#{seen[identity]}"
        executions.append(Execution(number, identity, root.start_time or None))
    return tuple(executions)


def _of_other_execution(node: SpanNode, chosen: SpanNode, roots: Sequence[SpanNode]) -> bool:
    identity = _identity(node)
    if identity is not None and _identity(chosen) is not None:
        return identity != _identity(chosen)
    return any(root is not chosen and root.trace_id == node.trace_id for root in roots)


def build_span_trace(read: SpanRead, run_id: str, execution: str | None = None) -> SpanTrace:
    by_run: dict[str, list[SpanNode]] = {}
    for node in read.spans:
        if node.run_id is not None:
            by_run.setdefault(node.run_id, []).append(node)
    parsed: dict[str, tuple[list[SpanNode], list[SpanNode]]] = {
        name: _attach(group) for name, group in by_run.items()
    }
    roots, orphans = parsed.get(run_id, ([], []))
    others = {name: found[0] for name, found in parsed.items() if name != run_id}
    seen = {run_id}
    if roots and (len(roots) > 1 or execution is not None):
        executions = span_executions(roots)
        chosen = roots[choose_execution(run_id, executions, execution).number - 1]
        if len(roots) > 1:
            orphans = [o for o in orphans if not _of_other_execution(o, chosen, roots)]
            roots = [chosen]
            _nest_child_runs(roots, others, seen, 0, one_execution=True)
            return SpanTrace(
                run_id=run_id,
                roots=tuple(roots),
                orphans=tuple(orphans),
                span_count=sum(1 for head in (*roots, *orphans) for _ in _walk(head)),
                torn_tail=read.torn_tail,
                invalid_lines=read.invalid_lines,
            )
    _nest_child_runs(roots, others, seen, 0)
    count = sum(len(by_run[name]) for name in seen if name in by_run)
    return SpanTrace(
        run_id=run_id,
        roots=tuple(roots),
        orphans=tuple(orphans),
        span_count=count,
        torn_tail=read.torn_tail,
        invalid_lines=read.invalid_lines,
    )


def trace_spans(path: str | Path, run_id: str, execution: str | None = None) -> SpanTrace:
    return build_span_trace(read_spans(path), run_id, execution)


def _node_fields(node: SpanNode) -> dict[str, Any]:
    return {
        "name": node.name,
        "trace_id": node.trace_id,
        "span_id": node.span_id,
        "unit": node.unit,
        "status": node.status,
        "description": node.description,
        "duration_ms": node.duration_ms,
        "attributes": dict(node.attributes),
        "events": [
            {"name": e.get("name"), "attributes": e.get("attributes") or {}} for e in node.events
        ],
        "links": [{"trace_id": t, "span_id": s} for t, s in node.links],
        "children": [],
    }


def _node_record(head: SpanNode) -> dict[str, Any]:
    record = _node_fields(head)
    stack: list[tuple[SpanNode, dict[str, Any]]] = [(head, record)]
    while stack:
        node, written = stack.pop()
        for child in node.children:
            child_record = _node_fields(child)
            written["children"].append(child_record)
            stack.append((child, child_record))
    return record


def _depth(head: SpanNode) -> int:
    deepest = 0
    stack = [(head, 1)]
    while stack:
        node, depth = stack.pop()
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in node.children)
    return deepest


def span_trace_record(trace: SpanTrace) -> dict[str, Any]:
    """The trace as nested JSON; a tree deeper than ``MAX_RECORD_DEPTH`` is refused."""
    depth = max((_depth(head) for head in (*trace.roots, *trace.orphans)), default=0)
    if depth > MAX_RECORD_DEPTH:
        raise ValueError(
            f"{MODULE}: span_trace_record: the span tree is {depth} levels deep, more than the "
            f"{MAX_RECORD_DEPTH} that nested JSON carries; use the tree or mermaid output"
        )
    return {
        "run_id": trace.run_id,
        "span_count": trace.span_count,
        "spans": [_node_record(root) for root in trace.roots],
        "orphans": [_node_record(orphan) for orphan in trace.orphans],
        "torn_tail": trace.torn_tail,
        "invalid_lines": list(trace.invalid_lines),
    }


def _clean(value: object) -> str:
    return _without_control_characters(str(value))


def _detail(node: SpanNode) -> str:
    parts: list[str] = []
    if node.unit == VERIFICATION_UNIT:
        for name in ("verifier_id", "decision", "diagnostic_codes"):
            value = node.attributes.get(f"{TYSTIO_PREFIX}{name}")
            if value:
                parts.append(f"{name}={_clean(value)}")
    elif node.unit == RUN_UNIT:
        parent = node.attributes.get(TYSTIO_PARENT_RUN)
        if parent:
            parts.append(f"parent_run={_clean(parent)}")
    return " ".join(parts)


def _release_text(release: Mapping[str, Any]) -> str:
    names = ("decision", "reason_code", "required_dimensions", "enforced")
    fields = ((name, release.get(f"{TYSTIO_PREFIX}{name}")) for name in names)
    return " ".join(f"{k}={_clean(v)}" for k, v in fields if v)


def _status_text(node: SpanNode) -> str:
    if node.failed:
        return f"ERROR {_clean(node.description)}" if node.description else ERROR_STATUS
    return node.status


def _label(node: SpanNode) -> str:
    if node.unit == RUN_UNIT:
        base = f"run {_clean(node.run_id)}"
    else:
        base = _clean(node.name)
    detail = _detail(node)
    return f"{base} [{_status_text(node)}]" + (f" {detail}" if detail else "")


def _tree_lines(head: SpanNode) -> Iterator[str]:
    stack: list[tuple[SpanNode, str, bool, bool]] = [(head, "", True, True)]
    while stack:
        node, prefix, last, top = stack.pop()
        if top:
            yield _label(node)
            child_prefix = ""
        else:
            yield f"{prefix}{'`-- ' if last else '|-- '}{_label(node)}"
            child_prefix = prefix + ("    " if last else "|   ")
        for release in node.releases():
            yield f"{child_prefix}  * {RELEASE_EVENT}: {_release_text(release)}"
        final = len(node.children) - 1
        stack.extend(
            (child, child_prefix, index == final, False)
            for index, child in reversed(list(enumerate(node.children)))
        )


def span_trace_tree(trace: SpanTrace) -> str:
    lines: list[str] = []
    for root in trace.roots:
        lines.extend(_tree_lines(root))
    if trace.orphans:
        lines.append("spans without a known parent:")
        for orphan in trace.orphans:
            lines.extend(f"  {line}" for line in _tree_lines(orphan))
    return "\n".join(lines) + "\n"


def _mermaid_text(node: SpanNode) -> list[str]:
    lines = [_label(node)]
    lines.extend(f"{RELEASE_EVENT}: {_release_text(r)}" for r in node.releases())
    return lines


def span_trace_mermaid(trace: SpanTrace) -> str:
    identifiers: dict[int, str] = {}
    lines = ["flowchart TD"]
    edges: list[str] = []
    failed: list[str] = []
    heads = [*trace.roots, *trace.orphans]
    stack: list[tuple[SpanNode, str | None]] = [(head, None) for head in reversed(heads)]
    while stack:
        node, parent = stack.pop()
        name = identifiers.setdefault(id(node), f"s{len(identifiers)}")
        lines.append(f"  {name}[{_mermaid_label(*_mermaid_text(node))}]")
        if node.failed:
            failed.append(name)
        if parent is not None:
            arrow = "-.->" if node.cross_run else "-->"
            edges.append(f"  {parent} {arrow} {name}")
        stack.extend((child, name) for child in reversed(node.children))
    lines.extend(edges)
    if failed:
        lines.append(f"  class {','.join(failed)} failed")
    lines.append("  classDef failed stroke:#c00,stroke-width:2px")
    return "\n".join(lines) + "\n"


__all__ = [
    "SpanFileUnavailable",
    "SpanNode",
    "SpanRead",
    "SpanTrace",
    "build_span_trace",
    "read_spans",
    "span_trace_mermaid",
    "span_trace_record",
    "span_trace_tree",
    "trace_spans",
]
