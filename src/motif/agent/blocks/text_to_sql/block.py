from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.text_to_sql.service import SqlPolicy, sql_by_model
from motif.agent.sdk import Context, block


@block(role="text_to_sql", description="질문을 읽기 전용 SQL로, 정책 검사")
async def text_to_sql(
    ctx: Context,
    question: str,
    *,
    model: ModelProvider,
    prompt: str,
    policy: SqlPolicy,
    schema: Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> str:
    require_attempts(attempts, "blocks/text_to_sql/block.py")
    return await sql_by_model(ctx, model, question, prompt, policy, schema or {}, attempts=attempts)
