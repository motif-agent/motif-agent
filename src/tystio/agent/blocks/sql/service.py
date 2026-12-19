from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from tystio.agent.blocks.repository.sql import Rows, SqlProvider, SqlQuery, run_query
from tystio.agent.blocks.sql.policy import SQL_MISSING, SqlInvalid, SqlPolicy, violations
from tystio.agent.sdk import Context

MODULE = "blocks/sql/service.py"
SQL_FIELD = "sql"
SQL_PROMPT = (
    "Write one read-only SQL SELECT statement in the dialect from the settings that answers the "
    "question. Use only the tables and columns of the schema in the settings, add a LIMIT, and "
    "write no comments."
)
SQL_SCHEMA = object_schema({SQL_FIELD: {"type": "string", "minLength": 1}}, [SQL_FIELD])


def permitted_sql(response: Mapping[str, Any], policy: SqlPolicy) -> str:
    sql = response.get(SQL_FIELD)
    if not isinstance(sql, str):
        raise SqlInvalid((SQL_MISSING,), module=MODULE)
    found = violations(sql, policy)
    if found:
        raise SqlInvalid(found, module=MODULE)
    return sql


async def sql_by_model(
    ctx: Context,
    model: ModelProvider,
    question: str,
    prompt: str | None,
    *,
    policy: SqlPolicy,
    schema: Mapping[str, Any],
    attempts: int,
) -> str:
    request = ModelRequest(
        prompt or SQL_PROMPT,
        question,
        {"schema": schema, "dialect": policy.dialect},
        SQL_SCHEMA,
    )
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: permitted_sql(response, policy),
        rejections=(SqlInvalid,),
        attempts=attempts,
    )


async def rows_of_permitted_sql(
    ctx: Context,
    source: SqlProvider,
    sql: str,
    policy: SqlPolicy,
    *,
    maximum_rows: int,
    parameters: Mapping[str, Any],
) -> Rows:
    found = violations(sql, policy)
    if found:
        raise SqlInvalid(found, module=MODULE)
    return await run_query(ctx, source, SqlQuery(sql, maximum_rows, parameters))
