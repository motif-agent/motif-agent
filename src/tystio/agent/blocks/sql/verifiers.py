from collections.abc import Sequence
from typing import Any

from tystio.agent.blocks.common import part_of
from tystio.agent.blocks.sql.policy import SQL_MISSING, SqlPolicy, violations
from tystio.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


class SqlPolicyVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        policy: SqlPolicy,
        *,
        field: str = "sql",
        verifier_id: str = "sql-policy",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._policy = policy
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        sql = self._sql_in(subject.value)
        found = (SQL_MISSING,) if sql is None else violations(sql, self._policy)
        if found:
            return VerificationResult(
                Verdict.FAIL, tuple(Diagnostic(code, self._field) for code in found)
            )
        return VerificationResult(Verdict.PASS)

    def _sql_in(self, value: Any) -> str | None:
        value = part_of(value, self._field)
        return value if isinstance(value, str) else None
