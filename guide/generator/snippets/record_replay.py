import asyncio
import tempfile
from datetime import UTC, datetime, timedelta

from tystio.agent.ext.replay.recording import (
    FileRecordVault,
    Recorder,
    RecordingLedger,
    Replayer,
    ReplayMiss,
)
from tystio.agent.sdk import MODEL_ACTION, OperationKind, Runtime, json_adapter

ROUTE = (OperationKind.MODEL_CALL, "local", MODEL_ACTION)
calls = 0


async def local_model(request: dict) -> dict:
    global calls
    calls += 1
    return {"answer": f"{request['topic']} within 30 days"}


async def ask(runtime: Runtime, run_id: str, topic: str) -> dict:
    async with runtime.run(run_id) as ctx:
        return await ctx.model("local", {"topic": topic})


def now() -> datetime:
    return datetime.now(UTC)


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        vault = FileRecordVault(directory, now, timedelta(days=7), frozenset({"replay"}))
        ledger = RecordingLedger()
        recorder = Recorder(vault, ledger, now, label="local")
        live = recorder.wrap(json_adapter(local_model))
        recording = Runtime.development(adapters={ROUTE: live})
        try:
            print("live", await ask(recording, "record-1", "refunds"), "calls", calls)
        finally:
            await recording.aclose()

        replayer = Replayer(vault, ledger=ledger)
        replaying = Runtime.development(adapters={ROUTE: replayer.adapter()})
        try:
            print("replayed", await ask(replaying, "replay-1", "refunds"), "calls", calls)
            try:
                await ask(replaying, "replay-2", "exchanges")
            except ReplayMiss:
                print("new request refused: no recording")
        finally:
            await replaying.aclose()
        print("hits", replayer.hits, "misses", replayer.misses)


asyncio.run(main())
