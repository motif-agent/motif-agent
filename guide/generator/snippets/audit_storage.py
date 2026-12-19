import asyncio
import tempfile
from pathlib import Path

from tystio.agent.app import App, JsonlAuditSink
from tystio.agent.ext.audit.outbox import OutboxAuditSink, OutboxShipper
from tystio.agent.ext.audit.sqlite import SqliteAuditSink
from tystio.agent.sdk import AuditSink, Context, ReleaseResult


async def answer_once(sink: AuditSink, run_id: str) -> None:
    app = App.development(audit=sink, banner=False, summary=False, trace=False)

    @app.agent()
    async def answer(ctx: Context) -> ReleaseResult:
        return await ctx.release({"answer": "Returns within 30 days."})

    try:
        await app.arun("answer", run_id=run_id)
    finally:
        await app.aclose()


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)

        store = SqliteAuditSink(folder / "audit.db")
        await answer_once(store, "request-1")
        reopened = SqliteAuditSink(folder / "audit.db")
        print("sqlite", [str(event.event_type) for event in reopened.events_for_run("request-1")])
        reopened.close()

        central: list[dict] = []
        outbox = OutboxAuditSink(
            JsonlAuditSink(folder / "outbox.jsonl"), max_pending_bytes=1_000_000
        )
        await answer_once(outbox, "request-2")
        print("waiting to ship", outbox.pending_bytes() > 0)
        shipper = OutboxShipper(folder / "outbox.jsonl", central.extend)
        print("shipped", shipper.ship_once(), "left", outbox.pending_bytes())
        print("central", sorted({record["run_id"] for record in central}))


asyncio.run(main())
