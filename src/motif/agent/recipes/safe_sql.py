from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks import sql
from motif.agent.blocks.repository.model import ModelProvider
from motif.agent.blocks.repository.sql import Rows, SqlProvider
from motif.agent.blocks.sql import SqlPolicy
from motif.agent.core.checks import require_count
from motif.agent.sdk import Context, block

__all__ = ["QueryAnswer", "ask_database"]

MODULE = "recipes/safe_sql.py"


@dataclass(frozen=True)
class QueryAnswer:
    sql: str
    rows: Rows
    truncated: bool

    @property
    def empty(self) -> bool:
        return not self.rows.rows

    def records(self) -> list[dict[str, Any]]:
        return [dict(zip(self.rows.columns, row, strict=True)) for row in self.rows.rows]

    @property
    def value(self) -> Any:
        return {
            "sql": self.sql,
            "columns": list(self.rows.columns),
            "rows": [list(row) for row in self.rows.rows],
            "truncated": self.truncated,
        }

    @property
    def evidence(self) -> tuple[Any, ...]:
        return ()


@block(
    role="safe_sql",
    description="Answer a question with read-only SQL that the policy allows, checked twice",
)
async def ask_database(
    ctx: Context,
    question: str,
    *,
    model: ModelProvider,
    source: SqlProvider,
    policy: SqlPolicy,
    schema: Mapping[str, Any] | None = None,
    maximum_rows: int = 100,
    prompt: str | None = None,
    attempts: int = 2,
) -> QueryAnswer:
    require_count(MODULE, "maximum_rows", maximum_rows, at_least=1)
    if not isinstance(question, str) or not question.strip():
        raise ValueError(f"{MODULE}: question: must be a non-empty string")
    statement = await sql.generate(
        ctx, question, model=model, prompt=prompt, policy=policy, schema=schema, attempts=attempts
    )
    fetched = await sql.query(
        ctx, statement, source=source, policy=policy, maximum_rows=maximum_rows + 1
    )
    truncated = len(fetched.rows) > maximum_rows
    rows = Rows(fetched.columns, fetched.rows[:maximum_rows])
    ctx.annotate("rows", "truncated" if truncated else "empty" if not rows.rows else "complete")
    return QueryAnswer(statement, rows, truncated)
