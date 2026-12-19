import asyncio
import os
import sys
from datetime import UTC, datetime

from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink
from tystio.agent.kernel.audit import AuditEvent, AuditEventType


def numbered(number: int, prefix: str = "e") -> AuditEvent:
    return AuditEvent(
        event_id=f"{prefix}{number}",
        timestamp=datetime(2026, 1, 1, 12, number % 60, tzinfo=UTC),
        event_type=AuditEventType.OPERATION_COMPLETED,
        run_id="run",
        attributes={"n": str(number)},
    )


async def _write_concurrently(path: str, worker: int, count: int) -> None:
    async with AsyncJsonlAuditSink(path, max_batch=16) as sink:
        await asyncio.gather(*(sink.append(numbered(n, f"w{worker}-")) for n in range(count)))


def write_from_a_process(path: str, worker: int, count: int) -> None:
    asyncio.run(_write_concurrently(path, worker, count))


if __name__ == "__main__":
    write_from_a_process(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
    os._exit(0)
