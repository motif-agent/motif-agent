from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.repository.sql import Rows, SqlProvider, SqlQuery, run_query
from motif.agent.blocks.text_to_sql import SqlInvalid, SqlPolicy, violations
from motif.agent.sdk import Context


async def rows_of_permitted_sql(
    ctx: Context,
    source: SqlProvider,
    sql: str,
    policy: SqlPolicy,
    maximum_rows: int,
    parameters: Mapping[str, Any],
) -> Rows:
    found = violations(sql, policy)
    if found:
        raise SqlInvalid(found, module="blocks/query_sql/service.py")
    return await run_query(ctx, source, SqlQuery(sql, maximum_rows, parameters))
