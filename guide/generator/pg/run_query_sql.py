import asyncio

from motif.agent.blocks.query_sql import query_sql
from motif.agent.blocks.text_to_sql import SqlInvalid, SqlPolicy
from motif.agent.sdk import Runtime
from pg_sql import postgres_source

READER = "postgresql://agent_reader:reader-pw@127.0.0.1:55432/support"
POLICY = SqlPolicy(
    tables=frozenset({"orders"}),
    columns={"orders": frozenset({"id", "customer", "total"})},
    dialect="postgres",
    maximum_limit=50,
)


async def main() -> None:
    warehouse = postgres_source("warehouse", READER)
    runtime = Runtime.development(providers=[warehouse])
    async with runtime.run("run-1") as ctx:
        rows = await query_sql(
            ctx,
            "SELECT customer, total FROM orders ORDER BY total DESC LIMIT 2",
            source=warehouse,
            policy=POLICY,
        )
        print(rows.columns, rows.rows)
        for sql in ("SELECT card_number FROM orders LIMIT 5", "DELETE FROM orders"):
            try:
                await query_sql(ctx, sql, source=warehouse, policy=POLICY)
            except SqlInvalid as error:
                print(error)


asyncio.run(main())
