from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.query_sql.service import rows_of_permitted_sql
from motif.agent.blocks.repository.sql import Rows, SqlProvider
from motif.agent.blocks.text_to_sql import SqlPolicy
from motif.agent.sdk import Context, block


@block(role="query_sql", description="Run read-only SQL after rechecking the policy")
async def query_sql(
    ctx: Context,
    sql: str,
    *,
    source: SqlProvider,
    policy: SqlPolicy,
    maximum_rows: int = 100,
    parameters: Mapping[str, Any] | None = None,
) -> Rows:
    if maximum_rows < 1:
        raise ValueError("blocks/query_sql/block.py: maximum_rows: must be at least 1")
    return await rows_of_permitted_sql(ctx, source, sql, policy, maximum_rows, parameters or {})
