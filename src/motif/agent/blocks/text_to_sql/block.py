from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.text_to_sql.policy import SqlPolicy, schema_of_policy
from motif.agent.blocks.text_to_sql.service import sql_by_model
from motif.agent.sdk import Context, block


@block(
    role="text_to_sql",
    description="Turn a question into read-only SQL and check it against the policy",
)
async def text_to_sql(
    ctx: Context,
    question: str,
    *,
    model: ModelProvider,
    prompt: str | None = None,
    policy: SqlPolicy,
    schema: Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> str:
    require_attempts(attempts, "blocks/text_to_sql/block.py")
    return await sql_by_model(
        ctx,
        model,
        question,
        prompt or "",
        policy,
        schema_of_policy(policy) if schema is None else schema,
        attempts=attempts,
    )
