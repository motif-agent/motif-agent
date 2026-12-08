import json
from collections.abc import Sequence

from motif.agent.blocks.common import part_of
from motif.agent.blocks.repository.master import (
    MasterProvider,
    MasterQuery,
    MasterResponseInvalid,
    lookup_master_in_verification,
)
from motif.agent.sdk import Diagnostic, Snapshot, Verdict, VerificationCalls, VerificationResult


class MasterCodeVerifier:
    verifier_version = "1"

    def __init__(
        self,
        dimension_id: str,
        master: MasterProvider,
        kind: str,
        *,
        field: str = "code",
        verifier_id: str = "master-code",
    ) -> None:
        self.dimension_id = dimension_id
        self.verifier_id = verifier_id
        self._master = master
        self._kind = kind
        self._field = field

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> VerificationResult:
        code = part_of(json.loads(subject.content), self._field)
        if not isinstance(code, str) or not code:
            return VerificationResult(Verdict.FAIL, (Diagnostic("code_missing", self._field),))
        try:
            records = await lookup_master_in_verification(
                calls, self._master, MasterQuery(self._kind, code, {"exact": True})
            )
        except MasterResponseInvalid:
            return VerificationResult(Verdict.UNKNOWN)
        if any(record.code == code for record in records):
            return VerificationResult(Verdict.PASS)
        return VerificationResult(Verdict.FAIL, (Diagnostic("code_not_in_master", self._field),))
