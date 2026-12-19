import builtins
import gc
import json
import logging
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from opentelemetry import trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import NoOpTracerProvider, StatusCode

from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.ext.integrations.otel.decorator import observe
from tystio.agent.ext.integrations.otel.export import (
    SPAN_LOCK_SECONDS,
    SpanFileExporter,
    span_file_provider,
)
from tystio.agent.ext.integrations.otel.loader import OtelUnavailable
from tystio.agent.ext.integrations.otel.mapping import (
    CALL_FAILURE_ATTRIBUTE,
    INPUT_ATTRIBUTE,
    OUTPUT_ATTRIBUTE,
    is_error_outcome,
    metric_attributes,
    span_attributes,
    span_name,
)
from tystio.agent.kernel.audit import AuditEvent, AuditEventType

T = AuditEventType


def event(kind: AuditEventType, run_id: str = "run-1", **fields: Any) -> AuditEvent:
    return AuditEvent(
        event_id="e",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=kind,
        run_id=run_id,
        **fields,
    )


class Harness:
    def __init__(self, **options: Any) -> None:
        self.exporter = InMemorySpanExporter()
        self.provider = TracerProvider()
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.reader = InMemoryMetricReader()
        self.meters = MeterProvider(metric_readers=[self.reader])
        self.bridge = OtelBridge(self.provider, self.meters, **options)

    def spans(self) -> dict[str, ReadableSpan]:
        return {span.name: span for span in self.exporter.get_finished_spans()}

    def metric_points(self, name: str) -> list[Any]:
        data = self.reader.get_metrics_data()
        assert data is not None
        points: list[Any] = []
        for resource in data.resource_metrics:
            for scope in resource.scope_metrics:
                for metric in scope.metrics:
                    if metric.name == name:
                        points.extend(metric.data.data_points)
        return points


def test_pure_helpers() -> None:
    e = event(T.BLOCK_STARTED, node_id="n1", operation_id="b1", attributes={"k": "v"})
    assert span_attributes(e) == {
        "agent.event_type": "block.started",
        "agent.run_id": "run-1",
        "agent.operation_id": "b1",
        "agent.node_id": "n1",
        "agent.attr.k": "v",
    }
    assert metric_attributes(e) == {"event_type": "block.started"}
    assert metric_attributes(event(T.RELEASE_DECIDED, decision="release")) == {
        "event_type": "release.decided",
        "decision": "release",
    }
    assert span_name("agent.block", e) == "agent.block n1"
    assert span_name("agent.operation", event(T.OPERATION_AUTHORIZED, target="crm")) == (
        "agent.operation crm"
    )
    assert span_name("agent.run", event(T.RUN_STARTED)) == "agent.run"
    assert is_error_outcome(event(T.OPERATION_DENIED)) is True
    assert is_error_outcome(event(T.RUN_COMPLETED, decision="completed")) is False
    assert is_error_outcome(event(T.RUN_COMPLETED, decision="withheld")) is True
    assert is_error_outcome(event(T.VERIFICATION_COMPLETED, decision="fail")) is True
    assert is_error_outcome(event(T.VERIFICATION_COMPLETED, decision="pass")) is False
    assert is_error_outcome(event(T.RUN_COMPLETED)) is False
    assert is_error_outcome(event(T.BLOCK_COMPLETED, decision="weird")) is False


def test_constructor_rejects_bad_limits() -> None:
    with pytest.raises(ValueError, match="max_open_runs: must be at least 1"):
        OtelBridge(max_open_runs=0)
    with pytest.raises(ValueError, match="max_value_chars: must be at least 1"):
        OtelBridge(max_value_chars=0)


def test_a_full_run_produces_nested_spans_with_status_events_and_metrics() -> None:
    h = Harness()
    bridge = h.bridge
    bridge.observe(event(T.RUN_STARTED, agent_id="agent-a"))
    bridge.observe(event(T.BLOCK_STARTED, operation_id="b1", node_id="draft"))
    bridge.observe(
        event(T.OPERATION_AUTHORIZED, operation_id="o1", parent_operation_id="b1", target="crm")
    )
    assert bridge.open_run_count() == 1
    assert bridge.open_span_count() == 3
    bridge.observe(event(T.OPERATION_COMPLETED, operation_id="o1", target="crm"))
    bridge.observe(event(T.BLOCK_COMPLETED, operation_id="b1", node_id="draft"))
    bridge.observe(event(T.RELEASE_DECIDED, parent_operation_id="run-1", decision="release"))
    bridge.observe(event(T.APPROVAL_CONSUMED, operation_id="zzz"))
    bridge.observe(event(T.RUN_COMPLETED, decision="completed"))
    spans = h.spans()
    assert set(spans) == {"agent.run", "agent.block draft", "agent.operation crm"}
    run, block, op = spans["agent.run"], spans["agent.block draft"], spans["agent.operation crm"]
    assert block.parent is not None and block.parent.span_id == run.context.span_id
    assert op.parent is not None and op.parent.span_id == block.context.span_id
    assert run.status.status_code is StatusCode.OK
    assert op.attributes is not None and op.attributes["agent.target"] == "crm"
    assert run.attributes is not None and run.attributes["agent.agent_id"] == "agent-a"
    assert [e.name for e in run.events] == ["release.decided", "approval.consumed"]
    assert bridge.open_span_count() == 0 and bridge.open_run_count() == 0
    counted = {p.attributes["event_type"]: p.value for p in h.metric_points("agent.events")}
    assert counted["run.started"] == 1 and counted["release.decided"] == 1
    durations = {p.attributes["event_type"] for p in h.metric_points("agent.operation.duration")}
    assert durations == {"operation.completed", "block.completed", "run.completed"}


def test_failures_set_error_status_and_unfinished_spans_are_closed() -> None:
    h = Harness()
    bridge = h.bridge
    bridge.observe(event(T.RUN_STARTED))
    bridge.observe(event(T.OPERATION_AUTHORIZED, operation_id="o1", target="a"))
    bridge.observe(event(T.OPERATION_DENIED, operation_id="o1", target="a", reason_code="nope"))
    bridge.observe(event(T.OPERATION_AUTHORIZED, operation_id="o2", target="b"))
    bridge.observe(event(T.OPERATION_COMPLETED, operation_id="ghost"))
    bridge.observe(event(T.RUN_COMPLETED, decision="withheld"))
    spans = h.spans()
    denied = spans["agent.operation a"]
    assert (denied.status.status_code, denied.status.description) == (StatusCode.ERROR, "nope")
    unfinished = spans["agent.operation b"]
    assert unfinished.attributes is not None and unfinished.attributes["agent.unfinished"] is True
    assert unfinished.status.description == "unfinished"
    run = spans["agent.run"]
    assert (run.status.status_code, run.status.description) == (StatusCode.ERROR, "withheld")


def test_an_event_without_run_spans_is_ignored_and_annotation_needs_an_owner() -> None:
    h = Harness()
    h.bridge.observe(event(T.POLICY_CHANGED, run_id="nobody"))
    h.bridge.observe(event(T.OPERATION_AUTHORIZED, run_id="r", operation_id="o"))
    h.bridge.observe(event(T.EFFECT_TRANSITIONED, run_id="r", operation_id="o"))
    h.bridge.observe(event(T.RUN_FAILED, run_id="r", reason_code="boom"))
    spans = h.spans()
    assert [e.name for e in spans["agent.operation"].events] == ["effect.transitioned"]
    assert spans["agent.run"].status.description == "boom"
    assert spans["agent.operation"].status.description == "unfinished"


def test_max_open_runs_evicts_the_oldest_run() -> None:
    h = Harness(max_open_runs=1)
    h.bridge.observe(event(T.RUN_STARTED, run_id="a"))
    h.bridge.observe(event(T.OPERATION_AUTHORIZED, run_id="a", operation_id="o", target="x"))
    h.bridge.observe(event(T.RUN_STARTED, run_id="b"))
    assert h.bridge.open_run_count() == 1
    evicted = h.spans()
    assert set(evicted) == {"agent.run", "agent.operation x"}
    assert all(
        s.attributes is not None and s.attributes["agent.unfinished"] for s in evicted.values()
    )


def test_ended_runs_are_remembered_only_up_to_a_bound() -> None:
    h = Harness(max_open_runs=1)
    for number in range(6):
        h.bridge.observe(event(T.RUN_STARTED, run_id=f"r{number}"))
        h.bridge.observe(event(T.RUN_COMPLETED, run_id=f"r{number}"))
    assert h.bridge.link("r5", "op", None) is None
    assert h.bridge.link("r1", "op", None) is not None
    assert h.bridge.link("r0", "op", None) is not None


def test_link_returns_hex_ids_and_handles_noop_and_failures(
    caplog: pytest.LogCaptureFixture,
) -> None:
    h = Harness()
    linked = h.bridge.link("run", "op", "parent")
    assert linked is not None
    trace_id, span_id = linked
    assert len(trace_id) == 32 and len(span_id) == 16
    assert h.bridge.open_span_count() == 3
    assert OtelBridge(NoOpTracerProvider()).link("run", "op", None) is None

    class Broken:
        def start_span(self, *args: object, **kwargs: object) -> object:
            raise RuntimeError("tracer down")

    broken = OtelBridge(h.provider)
    broken._tracer = Broken()  # type: ignore[assignment]
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.integrations.otel"):
        assert broken.link("run", "op", None) is None
        broken.observe(event(T.RUN_STARTED))
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("ext/integrations/otel/bridge.py: link: OtelBridge: failed with RuntimeError")
        for m in messages
    )
    assert any(
        m.startswith(
            "ext/integrations/otel/bridge.py: observe.span: OtelBridge: failed with RuntimeError"
        )
        for m in messages
    )
    assert "tracer down" not in caplog.text
    assert broken.failures == {"link": 1, "observe.span": 1}


def test_a_failing_counter_does_not_stop_span_recording(caplog: pytest.LogCaptureFixture) -> None:
    h = Harness()

    class BrokenCounter:
        def add(self, *args: object) -> None:
            raise RuntimeError("meter down")

    h.bridge._events = BrokenCounter()  # type: ignore[assignment]
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.integrations.otel"):
        h.bridge.observe(event(T.RUN_STARTED))
        h.bridge.observe(event(T.RUN_COMPLETED))
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("ext/integrations/otel/bridge.py: observe.counter: OtelBridge: failed with")
        for m in messages
    )
    assert set(h.spans()) == {"agent.run"}


def test_activate_and_observe_decorator_share_the_bridge_tracer() -> None:
    h = Harness(capture_bodies=True)
    assert h.bridge.link("run", "op", None) is not None

    @observe(attributes={"team": "a"})
    def step(ctx: object, value: int, extra: str = "d") -> dict[str, int]:
        return {"double": value * 2}

    with h.bridge.activate("unknown", "op"):
        pass
    with h.bridge.activate("run", "op"):
        assert step(object(), 3) == {"double": 6}
    h.bridge.observe(event(T.RUN_STARTED, run_id="run"))
    h.bridge.observe(event(T.RUN_COMPLETED, run_id="run"))
    spans = h.spans()
    observed = spans["step"]
    assert observed.attributes is not None
    assert json.loads(str(observed.attributes[INPUT_ATTRIBUTE])) == {"value": 3, "extra": "d"}
    assert json.loads(str(observed.attributes[OUTPUT_ATTRIBUTE])) == {"double": 6}
    assert observed.attributes["team"] == "a"
    unit = [s for s in h.exporter.get_finished_spans() if s.name == "agent.unit"]
    assert observed.parent is not None
    assert observed.parent.span_id in {s.context.span_id for s in unit}


def test_capture_bodies_false_hides_observed_values() -> None:
    with pytest.raises(ValueError, match="record_calls: call bodies are recorded only with"):
        Harness(capture_bodies=False, record_calls=True)
    h = Harness(capture_bodies=False)
    assert h.bridge.link("run", "op", None) is not None

    @observe("named")
    def step(value: int) -> int:
        return value

    with h.bridge.activate("run", "op"):
        step(1)
    h.bridge.record_exchange("run", "op", b"req", b"resp", failure=None)
    h.bridge.observe(event(T.RUN_STARTED, run_id="run"))
    h.bridge.observe(event(T.RUN_COMPLETED, run_id="run"))
    spans = {s.name: s for s in h.exporter.get_finished_spans()}
    assert spans["named"].attributes is not None
    assert INPUT_ATTRIBUTE not in spans["named"].attributes
    assert OUTPUT_ATTRIBUTE not in spans["named"].attributes
    for span in spans.values():
        assert span.attributes is not None and INPUT_ATTRIBUTE not in span.attributes


def test_record_exchange_redacts_and_truncates() -> None:
    h = Harness(
        capture_bodies=True,
        record_calls=True,
        redact=lambda text: text.replace("secret", "***"),
        max_value_chars=8,
    )
    h.bridge.record_exchange("run", "missing", b"x", None, failure=None)
    assert h.bridge.link("run", "op", None) is not None
    h.bridge.record_exchange("run", "op", b"secret!", b"0123456789", failure="timeout")
    h.bridge.link("run", "op2", None)
    h.bridge.record_exchange("run", "op2", b"\xff", None, failure=None)
    h.bridge.observe(event(T.RUN_STARTED, run_id="run"))
    h.bridge.observe(event(T.RUN_COMPLETED, run_id="run"))
    attributes = [dict(s.attributes or {}) for s in h.exporter.get_finished_spans()]
    recorded = [a for a in attributes if INPUT_ATTRIBUTE in a]
    by_input = {a[INPUT_ATTRIBUTE]: a for a in recorded}
    assert by_input["***!"][OUTPUT_ATTRIBUTE] == "0123456…"
    assert by_input["***!"][CALL_FAILURE_ATTRIBUTE] == "timeout"
    assert OUTPUT_ATTRIBUTE not in by_input["[withhe…"]
    off = Harness()
    assert off.bridge.link("run", "op", None) is not None
    off.bridge.record_exchange("run", "op", b"req", b"resp", failure="f")
    off.bridge.observe(event(T.RUN_STARTED, run_id="run"))
    off.bridge.observe(event(T.RUN_COMPLETED, run_id="run"))
    assert all(
        INPUT_ATTRIBUTE not in (s.attributes or {}) for s in off.exporter.get_finished_spans()
    )


async def test_observe_decorator_async_errors_and_unrecordable_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gc.collect()
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    @observe(
        tracer_provider=provider,
        max_chars=10,
        redact=str.upper,
        capture_input=True,
        capture_output=True,
    )
    async def fetch(item: object) -> str:
        return "abcdefghijklmnop"

    @observe(tracer_provider=provider, capture_input=True, capture_output=False)
    async def fail() -> None:
        raise KeyError("x")

    @observe(tracer_provider=provider, capture_input=False, capture_output=True)
    def unhashable() -> object:
        return {1: 2, "a": {3}}

    assert await fetch(object()) == "abcdefghijklmnop"
    with pytest.raises(KeyError):
        await fail()
    circular: list[object] = []
    circular.append(circular)

    @observe(tracer_provider=provider, capture_input=True)
    def loop(value: object) -> None:
        return None

    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.integrations.otel"):
        loop(circular)
    unhashable()
    spans = {s.name: s for s in exporter.get_finished_spans()}
    fetched = spans["fetch"].attributes or {}
    assert fetched[OUTPUT_ATTRIBUTE] == '"ABCDEFGH…'
    assert str(fetched[INPUT_ATTRIBUTE]).startswith('{"ITEM": ')
    assert spans["fail"].status.status_code is StatusCode.ERROR
    assert spans["fail"].status.description == "KeyError"
    assert INPUT_ATTRIBUTE not in (spans["loop"].attributes or {})
    assert (
        "ext/integrations/otel/decorator.py: observe: loop: input.value: failed with ValueError"
        in caplog.text
    )
    assert (spans["unhashable"].attributes or {})[OUTPUT_ATTRIBUTE] == '{"1": 2, "a": "{3}"}'
    with pytest.raises(ValueError, match="max_chars: must be at least 1"):
        observe(max_chars=0)


def test_observe_without_any_tracer_runs_the_function() -> None:
    @observe()
    def plain(x: int) -> int:
        return x + 1

    assert trace.get_current_span() is not None
    assert plain(1) == 2


def test_span_file_provider_writes_owner_only_json_lines(tmp_path: Path) -> None:
    path = tmp_path / "spans.jsonl"
    provider = span_file_provider(path)
    tracer = provider.get_tracer("t")
    with tracer.start_as_current_span("outer") as outer:
        with tracer.start_as_current_span("inner", links=[trace.Link(outer.get_span_context())]):
            pass
    provider.shutdown()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    records = [json.loads(line) for line in path.read_bytes().splitlines()]
    assert [r["name"] for r in records] == ["inner", "outer"]
    inner, outer_record = records
    assert not inner["context"]["trace_id"].startswith("0x")
    assert len(inner["context"]["span_id"]) == 16
    assert inner["parent_id"] == outer_record["context"]["span_id"]
    assert outer_record["parent_id"] is None
    assert inner["links"][0]["context"]["span_id"] == outer_record["context"]["span_id"]


def test_span_file_exporter_refuses_exposed_or_missing_files(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    exporter_provider = TracerProvider()
    memory = InMemorySpanExporter()
    exporter_provider.add_span_processor(SimpleSpanProcessor(memory))
    with exporter_provider.get_tracer("t").start_as_current_span("s"):
        pass
    finished = memory.get_finished_spans()
    path = tmp_path / "spans.jsonl"
    path.touch()
    path.chmod(0o644)
    exporter = SpanFileExporter(path)
    assert exporter.path == path
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.integrations.otel"):
        assert exporter.export(finished) is SpanExportResult.FAILURE
        missing = SpanFileExporter(tmp_path / "no" / "spans.jsonl")
        assert missing.export(finished) is SpanExportResult.FAILURE
    assert path.read_bytes() == b""
    assert "spans could not be written" in caplog.text
    assert exporter.force_flush() is True
    exporter.shutdown()


def test_missing_opentelemetry_raises_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def blocked(name: str, *args: object, **kwargs: object) -> object:
        if name.startswith("opentelemetry"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(OtelUnavailable, match=r"opentelemetry: .*tystio-agent\[otel\]"):
        OtelBridge()
    with pytest.raises(OtelUnavailable, match=r"tystio-agent\[otel\]"):
        observe()
    with pytest.raises(OtelUnavailable, match=r"opentelemetry-sdk: .*tystio-agent\[otel-file\]"):
        span_file_provider("x")


def test_the_package_exports_the_integration_without_importing_opentelemetry() -> None:
    probe = (
        "import sys\n"
        "from tystio.agent.ext.integrations.otel import OtelBridge, observe, span_file_provider\n"
        "assert not [name for name in sys.modules if name.startswith('opentelemetry')]\n"
    )
    subprocess.run([sys.executable, "-c", probe], check=True)


def test_a_held_span_file_lock_fails_the_export_instead_of_waiting(tmp_path: Path) -> None:
    import fcntl
    import os
    import time

    exporter_provider = TracerProvider()
    memory = InMemorySpanExporter()
    exporter_provider.add_span_processor(SimpleSpanProcessor(memory))
    with exporter_provider.get_tracer("t").start_as_current_span("s"):
        pass
    path = tmp_path / "spans.jsonl"
    holder = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(holder, fcntl.LOCK_EX)
        started = time.monotonic()
        result = SpanFileExporter(path).export(memory.get_finished_spans())
        waited = time.monotonic() - started
    finally:
        os.close(holder)
    assert result is SpanExportResult.FAILURE
    assert waited < SPAN_LOCK_SECONDS + 1
    assert SpanFileExporter(path).export(memory.get_finished_spans()) is SpanExportResult.SUCCESS


def test_observe_applies_the_redaction_of_the_active_bridge() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    bridge = OtelBridge(
        provider,
        capture_bodies=True,
        redact=lambda text: text.replace("sk-SECRET", "[REDACTED]"),
    )

    @observe()
    def build_prompt(prompt: str) -> str:
        return f"prompt={prompt}"

    bridge.link("run-1", "op-1", None)
    with bridge.activate("run-1", "op-1"):
        build_prompt("sk-SECRET")
    observed = [span for span in exporter.get_finished_spans() if span.name == "build_prompt"]
    attributes = dict(observed[0].attributes or {})
    assert "sk-SECRET" not in json.dumps(attributes)
    assert "[REDACTED]" in str(attributes["input.value"])


def test_observe_outside_the_bridge_context_follows_the_strictest_live_bridge() -> None:
    from concurrent.futures import ThreadPoolExecutor

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    @observe(tracer_provider=provider, capture_input=True)
    def build_prompt(prompt: str) -> str:
        return f"prompt={prompt}"

    def captured() -> Any:
        exporter.clear()
        with ThreadPoolExecutor(1) as pool:
            pool.submit(build_prompt, "sk-SECRET").result()
        return dict(exporter.get_finished_spans()[0].attributes or {}).get(INPUT_ATTRIBUTE)

    gc.collect()
    assert "sk-SECRET" in str(captured())
    quiet = OtelBridge(provider, capture_bodies=False)
    assert captured() is None
    del quiet
    gc.collect()
    redacting = OtelBridge(
        provider, capture_bodies=True, redact=lambda text: text.replace("sk-SECRET", "[R]")
    )
    assert "[R]" in str(captured())
    del redacting


def test_span_file_exporter_leaves_out_a_span_that_is_not_strict_json_and_writes_the_rest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    provider = TracerProvider()
    memory = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    tracer = provider.get_tracer("t")
    with tracer.start_as_current_span("unreadable") as span:
        span.set_attribute("score", float("nan"))
    with tracer.start_as_current_span("plain"):
        pass
    path = tmp_path / "spans.jsonl"
    exporter = SpanFileExporter(path)
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.integrations.otel"):
        assert exporter.export(memory.get_finished_spans()) is SpanExportResult.FAILURE
    assert [json.loads(line)["name"] for line in path.read_bytes().splitlines()] == ["plain"]
    assert "1 spans are not strict JSON and were left out" in caplog.text
    assert exporter.export(memory.get_finished_spans()[:1]) is SpanExportResult.FAILURE
    assert len(path.read_bytes().splitlines()) == 1
