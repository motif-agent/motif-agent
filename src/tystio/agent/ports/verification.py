from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Any, Protocol

from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.principal import PrincipalContext
from tystio.agent.kernel.receipts import Receipt, SealedReceiptSet, Verdict, VerificationResult

MODULE = "ports/verification.py"


class DiagnosticRecords(Protocol):
    def put(self, key: str, value: Mapping[str, object]) -> None: ...

    def get(self, key: str) -> Mapping[str, object] | None: ...


class VerificationCalls(Protocol):
    @property
    def principal(self) -> PrincipalContext: ...

    async def invoke(self, resource: str, action: str, value: Any) -> Any: ...

    async def lookup(self, resource: str, action: str, value: Any) -> Any: ...


class Verifier(Protocol):
    """Optional: method, independent_of_generator = True, uses_evidence = False."""

    @property
    def verifier_id(self) -> str: ...

    @property
    def verifier_version(self) -> str: ...

    @property
    def dimension_id(self) -> str: ...

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: tuple[Snapshot, ...]
    ) -> Verdict | VerificationResult: ...


class RevocationView(Protocol):
    def is_revoked(self, tag: str) -> bool: ...


class IssuanceLedger(Protocol):
    def record_issued(
        self, receipt: Receipt, evidence_digests: tuple[str, ...], run_id: str | None
    ) -> None: ...

    def prepare_seal(
        self,
        run_id: str,
        subject_digest: str,
        receipts: Sequence[Receipt],
        ttl: timedelta | None,
    ) -> SealedReceiptSet: ...

    def supersede(self, run_id: str, held: Receipt, newer: Receipt) -> None: ...


__all__ = ["DiagnosticRecords", "IssuanceLedger", "RevocationView", "VerificationCalls", "Verifier"]
