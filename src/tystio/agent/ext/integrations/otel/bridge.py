import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from tystio.agent.ext.integrations.otel import _scope
from tystio.agent.ext.integrations.otel.loader import load_api
from tystio.agent.ext.integrations.otel.mapping import (
    ATTRIBUTE_PREFIX,
    CALL_FAILURE_ATTRIBUTE,
    CHILD_RUN_ATTRIBUTE,
    DELEGATE_SPAN,
    DURATION_HISTOGRAM,
    END_SPAN_NAMES,
    EVENTS_COUNTER,
    INITIAL_SPAN_NAME,
    INPUT_ATTRIBUTE,
    INSTRUMENTATION_NAME,
    OPENED_AT_END,
    OUTPUT_ATTRIBUTE,
    PARENT_RUN_ATTRIBUTE,
    RUN_EVENTS,
    START_SPAN_NAMES,
    TYSTIO_PARENT_RUN,
    TYSTIO_PREFIX,
    UNFINISHED,
    error_description,
    is_error_outcome,
    metric_attributes,
    release_attributes,
    span_attributes,
    span_family,
    span_name,
    tystio_attributes,
)
from tystio.agent.ext.redaction import observable
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.checks import require_count
from tystio.agent.sdk.audit.emitter import RUN_END_EVENTS, FailureTally

if TYPE_CHECKING:
    from opentelemetry.metrics import Counter, Histogram, MeterProvider
    from opentelemetry.trace import Span, SpanContext, Tracer, TracerProvider

MODULE = "ext/integrations/otel/bridge.py"

DEFAULT_MAX_OPEN_RUNS = 1024
ENDED_RUNS_PER_OPEN_RUN = 4
DEFAULT_MAX_VALUE_CHARS = _scope.DEFAULT_MAX_VALUE_CHARS
BRIDGE_SUBJECT = "OtelBridge"
LINK_SITE = "link"
COUNTER_SITE = "observe.counter"
SPAN_SITE = "observe.span"


@dataclass
class _OpenSpan:
    span: "Span"
    started: float = field(default_factory=time.perf_counter)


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
        if record_calls and not capture_bodies:
            raise ValueError(
                f"{MODULE}: record_calls: call bodies are recorded only with capture_bodies=True"
            )
        self._record_calls = record_calls
        self._redact = redact
        self._max_value_chars = max_value_chars
        metrics, self._trace = load_api()
        self._tracer: Tracer = self._trace.get_tracer(
            INSTRUMENTATION_NAME, tracer_provider=tracer_provider
        )
        meter = metrics.get_meter(INSTRUMENTATION_NAME, meter_provider=meter_provider)
        self._events: Counter = meter.create_counter(EVENTS_COUNTER, unit="1")
        self._durations: Histogram = meter.create_histogram(DURATION_HISTOGRAM, unit="s")
        self._runs: dict[str, dict[str, _OpenSpan]] = {}
        self._ended_runs: OrderedDict[str, None] = OrderedDict()
        self._delegations: OrderedDict[str, SpanContext] = OrderedDict()
        self._active = _scope.ActiveBridge(self._tracer, capture_bodies, redact)
        _scope.count_live_policy(self._active)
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
        with _scope.entered(self._active), span_scope:
            yield

    def record_exchange(
        self,
        run_id: str,
        operation_id: str,
        request: bytes,
        response: bytes | None,
        *,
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
        span.set_attributes(tystio_attributes(event))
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
            span.add_link(context, {TYSTIO_PARENT_RUN: parent_run})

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
        span.set_attributes(tystio_attributes(event))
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
            k.replace(TYSTIO_PREFIX, f"{TYSTIO_PREFIX}release_"): v
            for k, v in recorded.items()
            if k.startswith(TYSTIO_PREFIX)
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


__all__ = ["DEFAULT_MAX_OPEN_RUNS", "OtelBridge"]
