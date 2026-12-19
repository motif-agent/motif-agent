from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.repository.model import ModelProvider, require_attempts
from tystio.agent.blocks.repository.sql import Rows, SqlProvider
from tystio.agent.blocks.sql.policy import SqlPolicy, schema_of_policy
from tystio.agent.blocks.sql.service import rows_of_permitted_sql, sql_by_model
from tystio.agent.kernel.checks import require_count
from tystio.agent.sdk import Context, block

MODULE = "blocks/sql/block.py"


@block(
    role="sql.generate",
    description="Turn a question into read-only SQL and check it against the policy",
)
async def generate(
    ctx: Context,
    question: str,
    *,
    model: ModelProvider,
    prompt: str | None = None,
    policy: SqlPolicy,
    schema: Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> str:
    require_attempts(attempts, MODULE)
    return await sql_by_model(
        ctx,
        model,
        question,
        prompt,
        policy=policy,
        schema=schema_of_policy(policy) if schema is None else schema,
        attempts=attempts,
    )


@block(role="sql.query", description="Run read-only SQL after rechecking the policy")
async def query(
    ctx: Context,
    sql: str,
    *,
    source: SqlProvider,
    policy: SqlPolicy,
    maximum_rows: int = 100,
    parameters: Mapping[str, Any] | None = None,
) -> Rows:
    require_count(MODULE, "maximum_rows", maximum_rows, at_least=1)
    return await rows_of_permitted_sql(
        ctx, source, sql, policy, maximum_rows=maximum_rows, parameters=parameters or {}
    )
