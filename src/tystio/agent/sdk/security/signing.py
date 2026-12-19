import logging
import threading
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import timedelta

from tystio.agent._internal.runtime.labels import LabelAuthority
from tystio.agent.kernel.checks import require_count, require_nonempty_text
from tystio.agent.kernel.clock import Clock
from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.labels import (
    DeclassificationGrant,
    SecurityLabel,
    SignedLabel,
    declassification_payload,
    label_payload,
)
from tystio.agent.kernel.receipts import (
    Diagnostic,
    Receipt,
    SealedReceiptSet,
    UnqualifiedVerifier,
    Verdict,
    VerificationResult,
    context_digest_of,
    declared_evidence_use,
    declared_independence,
    declared_method,
    diagnostic_record_key,
    diagnostics_from_record,
    diagnostics_record,
    signed_receipt_bytes,
    signed_set_bytes,
)
from tystio.agent.kernel.signing import Signer, hmac_tag
from tystio.agent.ports.verification import (
    DiagnosticRecords,
    IssuanceLedger,
    VerificationCalls,
    Verifier,
)

MODULE = "sdk/security/signing.py"
DEFAULT_MAX_DIAGNOSTIC_ENTRIES = 1024


class HmacSigner:
    def __init__(self, key: bytes) -> None:
        self._key = key

    def sign(self, payload: bytes) -> str:
        return hmac_tag(self._key, payload)


class ReceiptIssuer:
    def __init__(
        self,
        issuer_id: str,
        signer: Signer,
        ledger: IssuanceLedger,
        clock: Clock,
        *,
        ttl: timedelta,
        policy_version: str,
        qualified: frozenset[tuple[str, str, str]],
        diagnostic_records: DiagnosticRecords | None = None,
        max_diagnostic_entries: int = DEFAULT_MAX_DIAGNOSTIC_ENTRIES,
        evidence_blind: frozenset[tuple[str, str, str]] | None = None,
    ) -> None:
        require_count(MODULE, "max_diagnostic_entries", max_diagnostic_entries, at_least=1)
        require_nonempty_text(MODULE, "issuer_id", issuer_id)
        require_nonempty_text(MODULE, "policy_version", policy_version)
        self._issuer_id = issuer_id
        self._signer = signer
        self._ledger = ledger
        self._clock = clock
        self._ttl = ttl
        self._policy_version = policy_version
        self._qualified = qualified
        self._evidence_blind = evidence_blind
        self._diagnostics: dict[Receipt, tuple[Diagnostic, ...]] = {}
        self._diagnostics_lock = threading.Lock()
        self._max_diagnostic_entries = max_diagnostic_entries
        self._diagnostic_records = diagnostic_records

    @property
    def diagnostics(self) -> Mapping[Receipt, tuple[Diagnostic, ...]]:
        return self._diagnostics

    def recall_diagnostics(self, receipt_id: str) -> tuple[Diagnostic, ...]:
        with self._diagnostics_lock:
            for receipt, diagnostics in self._diagnostics.items():
                if receipt.tag == receipt_id:
                    return diagnostics
        if self._diagnostic_records is None:
            return ()
        stored = self._diagnostic_records.get(diagnostic_record_key(receipt_id))
        return () if stored is None else diagnostics_from_record(stored)

    async def issue(
        self,
        verifier: Verifier,
        calls: VerificationCalls,
        subject: Snapshot,
        evidence: Sequence[Snapshot] = (),
        *,
        run_id: str | None = None,
    ) -> Receipt:
        identity = (verifier.verifier_id, verifier.verifier_version, verifier.dimension_id)
        if identity not in self._qualified:
            raise UnqualifiedVerifier(f"{MODULE}: verifier: {identity} is not qualified")
        if not self._uses_evidence(verifier, identity):
            evidence = ()
        outcome = await _outcome_of(verifier, calls, subject, tuple(evidence))
        verdict = outcome.verdict
        issued_at = self._clock()
        unsigned = Receipt(
            subject_digest=subject.digest,
            context_digest=context_digest_of(evidence),
            verifier_id=verifier.verifier_id,
            verifier_version=verifier.verifier_version,
            dimension_id=verifier.dimension_id,
            verdict=verdict,
            issuer_id=self._issuer_id,
            policy_version=self._policy_version,
            issued_at=issued_at,
            expires_at=issued_at + self._ttl,
            tag="",
            method=declared_method(verifier),
            independent_of_generator=declared_independence(verifier),
            revisable=outcome.revisable,
        )
        receipt = replace(unsigned, tag=self._signer.sign(signed_receipt_bytes(unsigned)))
        self._retain_diagnostics(receipt, outcome.diagnostics)
        self._ledger.record_issued(receipt, tuple(item.digest for item in evidence), run_id)
        self._keep_diagnostics(receipt, outcome.diagnostics)
        return receipt

    def set_policy_version(self, policy_version: str) -> None:
        self._policy_version = policy_version

    def _uses_evidence(self, verifier: Verifier, identity: tuple[str, str, str]) -> bool:
        if self._evidence_blind is None:
            return declared_evidence_use(verifier)
        return identity not in self._evidence_blind

    def _retain_diagnostics(self, receipt: Receipt, diagnostics: tuple[Diagnostic, ...]) -> None:
        if self._diagnostic_records is not None and diagnostics:
            self._diagnostic_records.put(
                diagnostic_record_key(receipt.tag), diagnostics_record(diagnostics)
            )

    def _keep_diagnostics(self, receipt: Receipt, diagnostics: tuple[Diagnostic, ...]) -> None:
        with self._diagnostics_lock:
            for kept in tuple(self._diagnostics):
                if kept.expires_at <= receipt.issued_at:
                    self._diagnostics.pop(kept, None)
            if not diagnostics:
                return
            while len(self._diagnostics) >= self._max_diagnostic_entries:
                del self._diagnostics[next(iter(self._diagnostics))]
            self._diagnostics[receipt] = diagnostics

    def seal(
        self,
        run_id: str,
        subject_digest: str,
        receipts: Sequence[Receipt],
        *,
        ttl: timedelta | None = None,
    ) -> SealedReceiptSet:
        unsigned = self._ledger.prepare_seal(run_id, subject_digest, receipts, ttl)
        return replace(unsigned, tag=self._signer.sign(signed_set_bytes(unsigned)))

    def supersede(self, run_id: str, held: Receipt, newer: Receipt) -> None:
        self._ledger.supersede(run_id, held, newer)


class LabelIssuer:
    def __init__(self, issuer_id: str, signer: Signer, authority: LabelAuthority) -> None:
        self._issuer_id = require_nonempty_text(MODULE, "issuer_id", issuer_id)
        self._signer = signer
        self._authority = authority

    def label(self, run_id: str, value: Snapshot, label: SecurityLabel) -> SignedLabel:
        unsigned = SignedLabel(run_id, value.digest, label, self._issuer_id, "")
        return replace(unsigned, tag=self._signer.sign(label_payload(unsigned)))

    def declassify(
        self, run_id: str, declassifier_id: str, input_label: SecurityLabel, output: Snapshot
    ) -> DeclassificationGrant:
        declassifier = self._authority.declassifier_for(declassifier_id, input_label)
        unsigned = DeclassificationGrant(
            run_id,
            output.digest,
            declassifier_id,
            input_label,
            declassifier.output,
            self._issuer_id,
            "",
        )
        grant = replace(unsigned, tag=self._signer.sign(declassification_payload(unsigned)))
        self._authority.accept_declassification(grant)
        return grant


async def _outcome_of(
    verifier: Verifier,
    calls: VerificationCalls,
    subject: Snapshot,
    evidence: tuple[Snapshot, ...],
) -> VerificationResult:
    try:
        outcome = await verifier.verify(calls, subject, evidence)
        if isinstance(outcome, Verdict):
            return VerificationResult(outcome)
        if type(outcome) is VerificationResult:
            return VerificationResult(outcome.verdict, outcome.diagnostics, outcome.revisable)
    except Exception as error:
        logging.getLogger(__name__).warning(f"{MODULE}: outcome_of: verifier failed", exc_info=True)
        failure = Diagnostic(
            "verifier_error", target=verifier.verifier_id, detail=type(error).__name__
        )
        return VerificationResult(Verdict.UNKNOWN, (failure,))
    return VerificationResult(Verdict.UNKNOWN)


__all__ = [
    "HmacSigner",
    "LabelIssuer",
    "ReceiptIssuer",
]
