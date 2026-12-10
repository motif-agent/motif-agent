import functools
import inspect
import json
import logging
import math
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import TYPE_CHECKING, Any, cast

from motif.agent.core.assurance.receipt import Verdict
from motif.agent.core.assurance.release import ReleaseDecision
from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.core.checks import require_count
from motif.agent.core.digest import strict_json
from motif.agent.core.mediation.authorization import Decision
from motif.agent.ext.fileio import (
    append_owned,
)
from motif.agent.ext.redaction import Redactor, observable
from motif.agent.sdk.audit.emitter import FailureTally, Outcome
from motif.agent.sdk.errors import install_hint

if TYPE_CHECKING:
    from opentelemetry.metrics import Counter, Histogram, MeterProvider
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
    from opentelemetry.sdk.trace.export import SpanExportResult
    from opentelemetry.trace import Span, SpanContext, Tracer, TracerProvider

INSTRUMENTATION_NAME = "motif-agent"
INITIAL_SPAN_NAME = "agent.unit"
EVENTS_COUNTER = "agent.events"
DURATION_HISTOGRAM = "agent.operation.duration"
ATTRIBUTE_PREFIX = "agent."
SPAN_LOCK_SECONDS = 0.25
EVENT_ATTRIBUTE_PREFIX = "agent.attr."
UNFINISHED = "unfinished"
DEFAULT_MAX_OPEN_RUNS = 1024
ENDED_RUNS_PER_OPEN_RUN = 4
INSTALL_HINT = install_hint("otel")
FILE_INSTALL_HINT = install_hint("otel-file")
INPUT_ATTRIBUTE = "input.value"
OUTPUT_ATTRIBUTE = "output.value"
DEFAULT_MAX_VALUE_CHARS = 4096
CONTEXT_PARAMETER = "ctx"
HEX_PREFIX = "0x"
CALL_FAILURE_ATTRIBUTE = "agent.call.failure"
SPAN_CONTEXT_IDS = ("trace_id", "span_id")
MODULE = "ext/integrations/otel.py"
BRIDGE_SUBJECT = "OtelBridge"
LINK_SITE = "link"
COUNTER_SITE = "observe.counter"
SPAN_SITE = "observe.span"
DECORATOR_SITE = "observe"
RUN_END_EVENTS = frozenset({AuditEventType.RUN_COMPLETED, AuditEventType.RUN_FAILED})
RUN_EVENTS = RUN_END_EVENTS | {AuditEventType.RUN_STARTED}
UNIT_ATTRIBUTE = "unit"
AGENT_UNIT = "agent"
DELEGATE_UNIT = "delegate"
PARENT_RUN_ATTRIBUTE = "parent_run"
CHILD_RUN_ATTRIBUTE = "child_run"
MOTIF_PREFIX = "motif."
MOTIF_UNIT = f"{MOTIF_PREFIX}unit"
MOTIF_PARENT_RUN = f"{MOTIF_PREFIX}parent_run"
RUN_SPAN = "agent.run"
INVOKE_SPAN = "agent.invoke"
BLOCK_SPAN = "agent.block"
DELEGATE_SPAN = "agent.delegate"
OPERATION_SPAN = "agent.operation"
VERIFICATION_SPAN = "agent.verification"
BLOCK_SPAN_NAMES = MappingProxyType({AGENT_UNIT: INVOKE_SPAN, DELEGATE_UNIT: DELEGATE_SPAN})
BLOCK_UNITS = MappingProxyType(
    {INVOKE_SPAN: AGENT_UNIT, DELEGATE_SPAN: DELEGATE_UNIT, BLOCK_SPAN: "block"}
)
START_SPAN_NAMES = MappingProxyType(
    {
        AuditEventType.RUN_STARTED: RUN_SPAN,
        AuditEventType.BLOCK_STARTED: BLOCK_SPAN,
        AuditEventType.OPERATION_AUTHORIZED: OPERATION_SPAN,
    }
)
END_SPAN_NAMES = MappingProxyType(
    {
        AuditEventType.RUN_COMPLETED: RUN_SPAN,
        AuditEventType.RUN_FAILED: RUN_SPAN,
        AuditEventType.BLOCK_COMPLETED: BLOCK_SPAN,
        AuditEventType.BLOCK_FAILED: BLOCK_SPAN,
        AuditEventType.OPERATION_COMPLETED: OPERATION_SPAN,
        AuditEventType.OPERATION_FAILED: OPERATION_SPAN,
        AuditEventType.OPERATION_DENIED: OPERATION_SPAN,
        AuditEventType.VERIFICATION_COMPLETED: VERIFICATION_SPAN,
    }
)
SPAN_UNITS = MappingProxyType(
    {
        RUN_SPAN: "run",
        OPERATION_SPAN: "operation",
        VERIFICATION_SPAN: "verification",
    }
)
OPENED_AT_END = frozenset({AuditEventType.VERIFICATION_COMPLETED, AuditEventType.OPERATION_DENIED})
FAILED_END_EVENTS = frozenset(
    {
        AuditEventType.RUN_FAILED,
        AuditEventType.BLOCK_FAILED,
        AuditEventType.OPERATION_FAILED,
        AuditEventType.OPERATION_DENIED,
    }
)
DECISION_JUDGED_END_EVENTS = frozenset(
    {AuditEventType.RUN_COMPLETED, AuditEventType.VERIFICATION_COMPLETED}
)
SUCCESSFUL_DECISIONS = frozenset(
    {
        Verdict.PASS,
        Verdict.NOT_APPLICABLE,
        ReleaseDecision.RELEASE,
        Outcome.COMPLETED,
        Decision.APPROVED,
    }
)
SPAN_LABEL_FIELDS = MappingProxyType({BLOCK_SPAN: "node_id", INVOKE_SPAN: "node_id"})
EVENT_FIELDS = (
    "run_id",
    "operation_id",
    "parent_operation_id",
    "node_id",
    "agent_id",
    "target",
    "decision",
    "reason_code",
    "policy_version",
)


@dataclass(frozen=True)
class _ActiveBridge:
    tracer: "Tracer"
    capture_bodies: bool
    redact: Callable[[str], str] | None = None


_ACTIVE_BRIDGE: ContextVar[_ActiveBridge | None] = ContextVar(
    "agent_otel_active_bridge", default=None
)
_LIVE_POLICIES: "weakref.WeakValueDictionary[int, _ActiveBridge]" = weakref.WeakValueDictionary()


def _policy_without_context() -> tuple[bool, tuple[Redactor | None, ...]]:
    policies = list(_LIVE_POLICIES.values())
    allowed = all(policy.capture_bodies for policy in policies)
    return allowed, tuple(policy.redact for policy in policies)


class OtelUnavailable(Exception):
    def __init__(self, package: str = "opentelemetry", hint: str = INSTALL_HINT) -> None:
        super().__init__(f"{MODULE}: {package}: package is not installed; {hint}")


def _opentelemetry() -> tuple[ModuleType, ModuleType]:
    """Import the metrics and trace APIs late, so this module imports without the extra."""
    try:
        from opentelemetry import metrics, trace
    except ImportError as error:
        raise OtelUnavailable() from error
    return metrics, trace


@dataclass
class _OpenSpan:
    span: "Span"
    started: float = field(default_factory=time.perf_counter)


def span_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = {f"{ATTRIBUTE_PREFIX}event_type": str(event.event_type)}
    for name in EVENT_FIELDS:
        value = getattr(event, name)
        if value is not None:
            attributes[f"{ATTRIBUTE_PREFIX}{name}"] = value
    for key, value in event.attributes.items():
        attributes[f"{EVENT_ATTRIBUTE_PREFIX}{key}"] = value
    return attributes


def metric_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = {"event_type": str(event.event_type)}
    if event.decision is not None:
        attributes["decision"] = event.decision
    return attributes


def span_family(event: AuditEvent) -> str | None:
    family = START_SPAN_NAMES.get(event.event_type) or END_SPAN_NAMES.get(event.event_type)
    if family == BLOCK_SPAN:
        return BLOCK_SPAN_NAMES.get(event.attributes.get(UNIT_ATTRIBUTE, ""), BLOCK_SPAN)
    return family


def span_name(family: str, event: AuditEvent) -> str:
    if family == DELEGATE_SPAN:
        label: str | None = event.attributes.get(DELEGATE_UNIT, event.node_id)
    else:
        label = getattr(event, SPAN_LABEL_FIELDS.get(family, "target"))
    return family if label is None else f"{family} {label}"


def motif_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = {f"{MOTIF_PREFIX}run_id": event.run_id}
    family = span_family(event)
    if family is not None:
        attributes[MOTIF_UNIT] = BLOCK_UNITS.get(family) or SPAN_UNITS[family]
    for name in ("node_id", "agent_id"):
        value = getattr(event, name)
        if value is not None:
            attributes[f"{MOTIF_PREFIX}{name}"] = value
    parent_run = event.attributes.get(PARENT_RUN_ATTRIBUTE)
    if event.event_type is AuditEventType.RUN_STARTED and parent_run is not None:
        attributes[MOTIF_PARENT_RUN] = parent_run
    attributes.update(_outcome_attributes(event))
    return attributes


def _outcome_attributes(event: AuditEvent) -> dict[str, str]:
    found: dict[str, str] = {}
    if event.event_type is AuditEventType.VERIFICATION_COMPLETED:
        for name in ("verifier_id", "diagnostic_codes"):
            if name in event.attributes:
                found[f"{MOTIF_PREFIX}{name}"] = event.attributes[name]
    if event.event_type in END_SPAN_NAMES:
        if event.decision is not None:
            found[f"{MOTIF_PREFIX}decision"] = event.decision
        if event.reason_code is not None:
            found[f"{MOTIF_PREFIX}reason_code"] = event.reason_code
    return found


def release_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = span_attributes(event)
    values = {
        "decision": event.decision,
        "reason_code": event.reason_code,
        "required_dimensions": event.attributes.get("required_dimensions"),
        "enforced": event.attributes.get("enforced"),
    }
    attributes.update({f"{MOTIF_PREFIX}{k}": v for k, v in values.items() if v is not None})
    return attributes


def error_description(event: AuditEvent) -> str:
    if event.event_type is AuditEventType.VERIFICATION_COMPLETED:
        codes = event.attributes.get("diagnostic_codes")
        if codes:
            return codes
    return event.reason_code or event.decision or str(event.event_type)


def is_error_outcome(event: AuditEvent) -> bool:
    if event.event_type in FAILED_END_EVENTS:
        return True
    return (
        event.event_type in DECISION_JUDGED_END_EVENTS
        and event.decision is not None
        and event.decision not in SUCCESSFUL_DECISIONS
    )


class OtelBridge:
    def __init__(
        self,
        tracer_provider: "TracerProvider | None" = None,
        meter_provider: "MeterProvider | None" = None,
        *,
        max_open_runs: int = DEFAULT_MAX_OPEN_RUNS,
        capture_bodies: bool = False,
        record_calls: bool = False,
        redact: Callable[[str], str] | None = None,
        max_value_chars: int = DEFAULT_MAX_VALUE_CHARS,
    ) -> None:
        require_count(MODULE, "max_open_runs", max_open_runs, at_least=1)
        require_count(MODULE, "max_value_chars", max_value_chars, at_least=1)
        self._record_calls = record_calls and capture_bodies
        self._redact = redact
        self._max_value_chars = max_value_chars
        metrics, self._trace = _opentelemetry()
        self._tracer: Tracer = self._trace.get_tracer(
            INSTRUMENTATION_NAME, tracer_provider=tracer_provider
        )
        meter = metrics.get_meter(INSTRUMENTATION_NAME, meter_provider=meter_provider)
        self._events: Counter = meter.create_counter(EVENTS_COUNTER, unit="1")
        self._durations: Histogram = meter.create_histogram(DURATION_HISTOGRAM, unit="s")
        self._runs: dict[str, dict[str, _OpenSpan]] = {}
        self._ended_runs: OrderedDict[str, None] = OrderedDict()
        self._delegations: OrderedDict[str, SpanContext] = OrderedDict()
        self._active = _ActiveBridge(self._tracer, capture_bodies, redact)
        _LIVE_POLICIES[id(self._active)] = self._active
        self._max_open_runs = max_open_runs
        self._lock = threading.Lock()
        self._failures = FailureTally(MODULE, __name__)

    @property
    def failures(self) -> dict[str, int]:
        return {site: count for (site, _), count in self._failures.items()}

    def open_span_count(self) -> int:
        with self._lock:
            return sum(len(spans) for spans in self._runs.values())

    def open_run_count(self) -> int:
        with self._lock:
            return len(self._runs)

    def link(
        self, run_id: str, operation_id: str, parent_operation_id: str | None
    ) -> tuple[str, str] | None:
        try:
            with self._lock:
                if run_id in self._ended_runs:
                    return None
                span = self._open(run_id, operation_id, parent_operation_id).span
            context = span.get_span_context()
            if not context.is_valid:
                return None
            return (
                self._trace.format_trace_id(context.trace_id),
                self._trace.format_span_id(context.span_id),
            )
        except Exception as error:  # noqa: BLE001 -- telemetry failures are recorded, never raised into the run
            self._failures.record(LINK_SITE, BRIDGE_SUBJECT, error)
            return None

    def activate(self, run_id: str, operation_id: str) -> AbstractContextManager[object]:
        with self._lock:
            opened = self._runs.get(run_id, {}).get(operation_id)
        if opened is None:
            return nullcontext()
        return self._activated(
            self._trace.use_span(
                opened.span,
                end_on_exit=False,
                record_exception=False,
                set_status_on_exception=False,
            )
        )

    @contextmanager
    def _activated(self, span_scope: AbstractContextManager[object]) -> Iterator[None]:
        token = _ACTIVE_BRIDGE.set(self._active)
        try:
            with span_scope:
                yield
        finally:
            _ACTIVE_BRIDGE.reset(token)

    def record_exchange(
        self,
        run_id: str,
        operation_id: str,
        request: bytes,
        response: bytes | None,
        failure: str | None,
    ) -> None:
        if not self._record_calls:
            return
        with self._lock:
            opened = self._runs.get(run_id, {}).get(operation_id)
        if opened is None:
            return
        span = opened.span
        span.set_attribute(INPUT_ATTRIBUTE, self._call_text(request))
        if response is not None:
            span.set_attribute(OUTPUT_ATTRIBUTE, self._call_text(response))
        if failure is not None:
            span.set_attribute(CALL_FAILURE_ATTRIBUTE, self._call_text(failure))

    def _call_text(self, raw: bytes | str) -> str:
        return observable(raw, self._redact, max_chars=self._max_value_chars)

    def observe(self, event: AuditEvent) -> None:
        try:
            self._events.add(1, metric_attributes(event))
        except Exception as error:  # noqa: BLE001 -- telemetry failures are recorded, never raised into the run
            self._failures.record(COUNTER_SITE, BRIDGE_SUBJECT, error)
        try:
            with self._lock:
                elapsed = self._record_span(event)
            if elapsed is not None:
                self._durations.record(elapsed, {"event_type": str(event.event_type)})
        except Exception as error:  # noqa: BLE001 -- telemetry failures are recorded, never raised into the run
            self._failures.record(SPAN_SITE, BRIDGE_SUBJECT, error)

    def _record_span(self, event: AuditEvent) -> float | None:
        unit_id = event.run_id if event.event_type in RUN_EVENTS else event.operation_id
        run_ends = event.event_type in RUN_END_EVENTS
        if event.event_type is AuditEventType.RUN_STARTED:
            self._ended_runs.pop(event.run_id, None)
        try:
            if run_ends:
                self._close_unfinished(event.run_id)
            if event.event_type in START_SPAN_NAMES and unit_id is not None:
                self._start(event, unit_id)
            elif event.event_type in END_SPAN_NAMES and unit_id is not None:
                return self._end(event, unit_id)
            else:
                self._annotate(event)
            return None
        finally:
            if run_ends:
                self._runs.pop(event.run_id, None)
                self._remember_ended(event.run_id)

    def _remember_ended(self, run_id: str) -> None:
        self._ended_runs[run_id] = None
        self._ended_runs.move_to_end(run_id)
        while len(self._ended_runs) > self._max_open_runs * ENDED_RUNS_PER_OPEN_RUN:
            self._ended_runs.popitem(last=False)

    def _open(self, run_id: str, unit_id: str, parent_id: str | None) -> _OpenSpan:
        existing = self._runs.get(run_id, {}).get(unit_id)
        if existing is not None:
            return existing
        if unit_id == run_id:
            self._make_room_for(run_id)
            span = self._tracer.start_span(INITIAL_SPAN_NAME)
        else:
            parent = self._open(run_id, parent_id or run_id, None)
            context = self._trace.set_span_in_context(parent.span)
            span = self._tracer.start_span(INITIAL_SPAN_NAME, context=context)
        opened = _OpenSpan(span)
        self._runs.setdefault(run_id, {})[unit_id] = opened
        return opened

    def _make_room_for(self, run_id: str) -> None:
        while run_id not in self._runs and len(self._runs) >= self._max_open_runs:
            oldest = next(iter(self._runs))
            try:
                self._close_unfinished(oldest, including_root=True)
            finally:
                self._runs.pop(oldest, None)

    def _start(self, event: AuditEvent, unit_id: str) -> None:
        parent_id = None if unit_id == event.run_id else event.parent_operation_id
        span = self._open(event.run_id, unit_id, parent_id).span
        family = span_family(event) or START_SPAN_NAMES[event.event_type]
        span.update_name(span_name(family, event))
        span.set_attributes(span_attributes(event))
        span.set_attributes(motif_attributes(event))
        if event.event_type is AuditEventType.RUN_STARTED:
            self._link_parent_run(span, event)
        elif family == DELEGATE_SPAN:
            self._remember_delegation(span, event)

    def _remember_delegation(self, span: "Span", event: AuditEvent) -> None:
        child = event.attributes.get(CHILD_RUN_ATTRIBUTE)
        context = span.get_span_context()
        if child is None or not context.is_valid:
            return
        self._delegations[child] = context
        while len(self._delegations) > self._max_open_runs * ENDED_RUNS_PER_OPEN_RUN:
            self._delegations.popitem(last=False)

    def _link_parent_run(self, span: "Span", event: AuditEvent) -> None:
        parent_run = event.attributes.get(PARENT_RUN_ATTRIBUTE)
        if parent_run is None:
            return
        context = self._delegations.pop(event.run_id, None)
        if context is None:
            parent = self._runs.get(parent_run, {}).get(parent_run)
            context = None if parent is None else parent.span.get_span_context()
        if context is not None and context.is_valid:
            span.add_link(context, {MOTIF_PARENT_RUN: parent_run})

    def _end(self, event: AuditEvent, unit_id: str) -> float | None:
        open_span = self._runs.get(event.run_id, {}).pop(unit_id, None)
        if open_span is None and event.event_type in OPENED_AT_END:
            self._open(event.run_id, unit_id, event.parent_operation_id)
            open_span = self._runs[event.run_id].pop(unit_id)
        if open_span is None:
            return None
        span = open_span.span
        family = span_family(event) or END_SPAN_NAMES[event.event_type]
        span.update_name(span_name(family, event))
        span.set_attributes(span_attributes(event))
        span.set_attributes(motif_attributes(event))
        if is_error_outcome(event):
            span.set_status(self._trace.StatusCode.ERROR, error_description(event))
        else:
            span.set_status(self._trace.StatusCode.OK)
        span.end()
        return time.perf_counter() - open_span.started

    def _annotate(self, event: AuditEvent) -> None:
        spans = self._runs.get(event.run_id)
        if not spans:
            return
        candidates = (
            (event.parent_operation_id,)
            if event.event_type is AuditEventType.RELEASE_DECIDED
            else (event.operation_id, event.parent_operation_id)
        )
        owner = next(
            (spans[unit] for unit in candidates if unit is not None and unit in spans),
            spans.get(event.run_id),
        )
        if owner is None:
            return
        if event.event_type is not AuditEventType.RELEASE_DECIDED:
            owner.span.add_event(str(event.event_type), span_attributes(event))
            return
        recorded = release_attributes(event)
        owner.span.add_event(str(event.event_type), recorded)
        summary = {
            k.replace(MOTIF_PREFIX, f"{MOTIF_PREFIX}release_"): v
            for k, v in recorded.items()
            if k.startswith(MOTIF_PREFIX)
        }
        owner.span.set_attributes(summary)
        root = spans.get(event.run_id)
        if root is not None and root is not owner:
            root.span.set_attributes(summary)

    def _close_unfinished(self, run_id: str, *, including_root: bool = False) -> None:
        spans = self._runs.get(run_id, {})
        unfinished = [unit for unit in spans if including_root or unit != run_id]
        for unit in reversed(unfinished):
            span = spans.pop(unit).span
            span.set_attribute(f"{ATTRIBUTE_PREFIX}{UNFINISHED}", True)
            span.set_status(self._trace.StatusCode.ERROR, UNFINISHED)
            span.end()


def _strict_value(value: object, *, path: frozenset[int] = frozenset()) -> object:
    """The value with NaN and infinities as text, so it serializes to JSON with one reading."""
    if isinstance(value, float) and not math.isfinite(value):
        return repr(value)
    if not isinstance(value, dict | list | tuple):
        return value
    if id(value) in path:
        raise ValueError(f"{MODULE}: observe: value refers to itself")
    inner = path | {id(value)}
    if isinstance(value, dict):
        return {key: _strict_value(item, path=inner) for key, item in value.items()}
    return [_strict_value(item, path=inner) for item in value]


def _value_text(value: object, redactors: tuple[Redactor | None, ...], max_chars: int) -> str:
    text = json.dumps(_strict_value(value), ensure_ascii=False, default=repr, allow_nan=False)
    return observable(text, *redactors, max_chars=max_chars)


@dataclass(frozen=True)
class _Capture:
    inputs: bool
    outputs: bool
    redactors: tuple[Redactor | None, ...]


def _tracer_for(trace: Any, active: _ActiveBridge | None, provider: Any) -> Any:
    if provider is not None:
        return trace.get_tracer(INSTRUMENTATION_NAME, tracer_provider=provider)
    if active is not None:
        return active.tracer
    return trace.get_tracer(INSTRUMENTATION_NAME)


def _capture_of(
    active: _ActiveBridge | None, capture_input: bool | None, capture_output: bool | None
) -> _Capture:
    """Bodies are recorded only where the bridge allows them; inside a bridge, by default."""
    if active is None:
        allowed, redactors = _policy_without_context()
    else:
        allowed, redactors = active.capture_bodies, (active.redact,)
    by_default = active is not None
    return _Capture(
        inputs=allowed and (by_default if capture_input is None else capture_input),
        outputs=allowed and (by_default if capture_output is None else capture_output),
        redactors=tuple(redactors),
    )


def observe[**P, R](  # noqa: C901 -- nested wrappers count here; each piece is small
    name: str | None = None,
    *,
    attributes: Mapping[str, str] | None = None,
    capture_input: bool | None = None,
    capture_output: bool | None = None,
    redact: Callable[[str], str] | None = None,
    max_chars: int = DEFAULT_MAX_VALUE_CHARS,
    tracer_provider: "TracerProvider | None" = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    require_count(f"{MODULE}: observe", "max_chars", max_chars, at_least=1)
    _, trace = _opentelemetry()
    fixed_attributes = dict(attributes or {})

    def decorate(  # noqa: C901 -- the sync and async wrappers it builds count here
        function: Callable[P, R],
    ) -> Callable[P, R]:
        signature = inspect.signature(function)
        observed_name = name or function.__name__
        failures = FailureTally(MODULE, __name__)

        def record(
            span: "Span",
            key: str,
            value: Callable[[], object],
            bridge_redactors: tuple[Redactor | None, ...],
        ) -> None:
            try:
                text = _value_text(value(), (redact, *bridge_redactors), max_chars)
                span.set_attribute(key, text)
            except Exception as error:  # noqa: BLE001 -- telemetry failures are recorded, never raised into the run
                failures.record(f"{DECORATOR_SITE}: {observed_name}", key, error)

        def arguments(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            return {k: v for k, v in bound.arguments.items() if k != CONTEXT_PARAMETER}

        @contextmanager
        def observed(
            args: tuple[Any, ...], kwargs: dict[str, Any]
        ) -> Iterator[Callable[[object], None]]:
            active = _ACTIVE_BRIDGE.get()
            tracer = _tracer_for(trace, active, tracer_provider)
            capture = _capture_of(active, capture_input, capture_output)
            inputs, outputs, bridge_redactors = capture.inputs, capture.outputs, capture.redactors
            with tracer.start_as_current_span(
                observed_name, record_exception=False, set_status_on_exception=False
            ) as span:
                span.set_attributes(fixed_attributes)
                if inputs:
                    record(span, INPUT_ATTRIBUTE, lambda: arguments(args, kwargs), bridge_redactors)

                def finish(result: object) -> None:
                    if outputs:
                        record(span, OUTPUT_ATTRIBUTE, lambda: result, bridge_redactors)

                try:
                    yield finish
                except Exception as error:
                    span.set_status(trace.StatusCode.ERROR, type(error).__name__)
                    raise

        if inspect.iscoroutinefunction(function):

            @functools.wraps(function)
            async def run_async(*args: P.args, **kwargs: P.kwargs) -> Any:
                with observed(args, kwargs) as finish:
                    result = await function(*args, **kwargs)
                    finish(result)
                    return result

            return cast(Callable[P, R], run_async)

        @functools.wraps(function)
        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            with observed(args, kwargs) as finish:
                result = function(*args, **kwargs)
                finish(result)
                return result

        return run

    return decorate


def _bare_hex(value: object) -> object:
    return value.removeprefix(HEX_PREFIX) if isinstance(value, str) else value


def _bare_context(context: object) -> None:
    if isinstance(context, dict):
        for key in SPAN_CONTEXT_IDS:
            if key in context:
                context[key] = _bare_hex(context[key])


def span_line(span: "ReadableSpan") -> bytes:
    record = strict_json(span.to_json(indent=None))
    _bare_context(record.get("context"))
    record["parent_id"] = _bare_hex(record.get("parent_id"))
    for link in record.get("links") or ():
        if isinstance(link, dict):
            _bare_context(link.get("context"))
    return json.dumps(record, ensure_ascii=False).encode("utf-8") + b"\n"


class SpanFileExporter:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def export(self, spans: Sequence["ReadableSpan"]) -> "SpanExportResult":
        from opentelemetry.sdk.trace.export import SpanExportResult

        lines: list[bytes] = []
        unreadable = 0
        for span in spans:
            try:
                lines.append(span_line(span))
            except (ValueError, RecursionError):
                unreadable += 1
        if unreadable:
            logging.getLogger(__name__).warning(
                "%s: export: %s: %d spans are not strict JSON and were left out",
                MODULE,
                self._path,
                unreadable,
            )
        try:
            if lines:
                self._append(b"".join(lines))
        except OSError:
            logging.getLogger(__name__).warning(
                "%s: export: %s: spans could not be written",
                MODULE,
                self._path,
                exc_info=True,
            )
            return SpanExportResult.FAILURE
        return SpanExportResult.FAILURE if unreadable else SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True

    def _append(self, lines: bytes) -> None:
        append_owned(self._path, lines, durable=False, lock_seconds=SPAN_LOCK_SECONDS)


def span_file_provider(path: str | Path) -> "SdkTracerProvider":
    try:
        from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    except ImportError as error:
        raise OtelUnavailable("opentelemetry-sdk", FILE_INSTALL_HINT) from error
    provider = SdkTracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(cast(Any, SpanFileExporter(path))))
    return provider


__all__ = [
    "ATTRIBUTE_PREFIX",
    "CALL_FAILURE_ATTRIBUTE",
    "END_SPAN_NAMES",
    "INPUT_ATTRIBUTE",
    "MOTIF_PREFIX",
    "OUTPUT_ATTRIBUTE",
    "RUN_EVENTS",
    "RUN_SPAN",
    "START_SPAN_NAMES",
    "UNFINISHED",
    "OtelBridge",
    "OtelUnavailable",
    "SpanFileExporter",
    "error_description",
    "is_error_outcome",
    "metric_attributes",
    "motif_attributes",
    "observe",
    "release_attributes",
    "span_attributes",
    "span_family",
    "span_file_provider",
    "span_line",
    "span_name",
]
