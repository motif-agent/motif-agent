from datetime import UTC, datetime
from typing import Any

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.kernel.audit import AuditEvent, AuditEventType


def event(kind: AuditEventType, **fields: Any) -> AuditEvent:
    return AuditEvent(
        event_id="e", timestamp=datetime.now(UTC), event_type=kind, run_id="run-1", **fields
    )


def test_a_link_after_the_run_ended_leaves_no_open_spans() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    bridge = OtelBridge(provider)
    bridge.observe(event(AuditEventType.RUN_STARTED))
    assert bridge.link("run-1", "op-1", None) is not None
    bridge.observe(event(AuditEventType.RUN_COMPLETED, decision="completed"))
    assert bridge.link("run-1", "op-2", None) is None
    assert bridge.open_run_count() == 0
    assert bridge.open_span_count() == 0
    bridge.observe(event(AuditEventType.RUN_STARTED))
    assert bridge.link("run-1", "op-3", None) is not None
