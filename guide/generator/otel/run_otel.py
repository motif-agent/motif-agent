import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "svc" / "app"))

from motif.agent.ext.audit_jsonl import JsonlAuditSink, events_for_run
from otel_setup import otel_bridge
from secure_runtime import PRINCIPAL, build_runtime
from support_agent import support_agent


async def main() -> None:
    bridge, tracer_provider, meter_provider = otel_bridge()
    keys = Path(__file__).parent.parent / "svc" / "app" / "keys"
    runtime = build_runtime(
        Path("data"),
        keys,
        audit=JsonlAuditSink("data/audit.jsonl"),
        observers=(bridge,),
        trace_link=bridge,
    )
    async with runtime.run("otel-run-1", PRINCIPAL) as ctx:
        result = await support_agent(ctx, "연차는 며칠인가요?")
    print(result.decision, result.reason)
    tracer_provider.force_flush()
    meter_provider.force_flush()
    events = events_for_run(Path("data/audit.jsonl"), "otel-run-1")
    print("trace ids in audit:", sorted({e.trace_id for e in events if e.trace_id}))
    print("open spans after run:", bridge.open_span_count())


asyncio.run(main())
