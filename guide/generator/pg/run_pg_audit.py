import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "svc" / "app"))

from pg_audit import PostgresAuditSink
from secure_runtime import PRINCIPAL, build_runtime
from support_agent import support_agent

AUDIT = "postgresql://agent_audit:audit-pw@127.0.0.1:55432/support"


async def main(run_id: str) -> None:
    keys = Path(__file__).parent.parent / "svc" / "app" / "keys"
    runtime = build_runtime(Path("data"), keys, audit=PostgresAuditSink(AUDIT))
    try:
        async with runtime.run(run_id, PRINCIPAL) as ctx:
            result = await support_agent(ctx, "연차는 며칠인가요?")
        print(run_id, result.decision, result.reason)
    except Exception as error:
        print(run_id, type(error).__name__, error)


asyncio.run(main(sys.argv[1]))
