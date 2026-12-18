import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Any, Protocol

from motif.agent.core.assurance.evidence import EvidenceStatus, EvidenceView
from motif.agent.core.checks import declared_member, require_count, require_nonempty_text
from motif.agent.core.digest import Snapshot, canonical_bytes, digest_of_bytes
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.runs.clock import Clock
from motif.agent.core.runs.run_identity import OpenRuns, RunNotOpen
from motif.agent.core.signing import SignatureVerifier, key_state_of, payload_signature_holds
from motif.agent.core.text import shortened

MODULE = "core/assurance/receipt.py"
EVIDENCE_CAPACITY_EXCEEDED = "evidence_capacity_exceeded"
DEFAULT_MAX_EVIDENCE_RECORDS = 65536
MAX_DIAGNOSTICS = 10
MAX_DIAGNOSTIC_FIELD_LENGTH = 200
OMITTED_DIAGNOSTICS_CODE = "diagnostics_omitted"
RECEIPT_DOMAIN = b"receipt:"
RECEIPT_SET_DOMAIN = b"receipt-set:"
AUTHENTICATED_CACHE_SIZE = 1024
_PLAIN_ZONES = (timezone, type(None))
LEDGER_OWNER = "receipt_ledger"


class Verdict(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class VerificationMethod(StrEnum):
    DETERMINISTIC = "deterministic"
    MODEL_BASED = "model_based"
    HUMAN = "human"


class ReceiptState(StrEnum):
    VALID = "valid"
    FORGED = "forged"
    EXPIRED = "expired"
    REVOKED = "revoked"
    UNQUALIFIED = "unqualified"
    POLICY_MISMATCH = "policy_mismatch"
    EVIDENCE_INVALID = "evidence_invalid"


class SealedSetState(StrEnum):
    VALID = "valid"
    SIGNATURE_INVALID = "signature_invalid"
    RUN_MISMATCH = "run_mismatch"
    SUBJECT_MISMATCH = "subject_mismatch"
    EXPIRED = "expired"
    STALE = "stale"
    INCOMPLETE = "incomplete"
    LEDGER_MISSING = "ledger_missing"


_GENUINE_STANDINGS = frozenset({ReceiptState.VALID, ReceiptState.POLICY_MISMATCH})
_STATES_BEFORE_EXPIRY = frozenset(
    {ReceiptState.FORGED, ReceiptState.POLICY_MISMATCH, ReceiptState.UNQUALIFIED}
)


class UnqualifiedVerifier(Exception): ...


class ReceiptSetRefused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"{MODULE}: seal: {reason}")
        self.reason = reason


class ReceiptRecordRefused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"{MODULE}: record_issued: {reason}")
        self.reason = reason


def _bounded_text(value: object) -> str:
    if isinstance(value, StrEnum):
        value = value.value
    if type(value) is not str:
        raise TypeError(f"{MODULE}: diagnostic: fields must be plain strings")
    return shortened(value, MAX_DIAGNOSTIC_FIELD_LENGTH)


@dataclass(frozen=True)
class Diagnostic:
    code: str
    target: str = ""
    detail: str = ""

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "code", self.code)
        object.__setattr__(self, "code", _bounded_text(self.code))
        object.__setattr__(self, "target", _bounded_text(self.target))
        object.__setattr__(self, "detail", _bounded_text(self.detail))


def _bounded_diagnostics(items: tuple[object, ...]) -> tuple[Diagnostic, ...]:
    rebuilt: list[Diagnostic] = []
    for item in items:
        if type(item) is not Diagnostic:
            raise TypeError(f"{MODULE}: verification_result: diagnostics must be Diagnostics")
        rebuilt.append(Diagnostic(item.code, item.target, item.detail))
    if len(rebuilt) <= MAX_DIAGNOSTICS:
        return tuple(rebuilt)
    kept = MAX_DIAGNOSTICS - 1
    omitted = Diagnostic(OMITTED_DIAGNOSTICS_CODE, "", f"{len(rebuilt) - kept} more")
    return (*rebuilt[:kept], omitted)


class DiagnosticRecords(Protocol):
    def put(self, key: str, value: Mapping[str, object]) -> None: ...

    def get(self, key: str) -> Mapping[str, object] | None: ...


def diagnostic_record_key(receipt_id: str) -> str:
    return digest_of_bytes(receipt_id.encode("utf-8"))


def diagnostics_record(diagnostics: tuple[Diagnostic, ...]) -> dict[str, object]:
    return {
        "diagnostics": [
            {"code": d.code, "target": d.target, "detail": d.detail} for d in diagnostics
        ]
    }


def diagnostics_from_record(value: Mapping[str, object]) -> tuple[Diagnostic, ...]:
    items = value.get("diagnostics")
    if set(value) != {"diagnostics"} or not isinstance(items, list):
        raise ValueError(f"{MODULE}: diagnostic_records: record is malformed")
    decoded = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"code", "target", "detail"}:
            raise ValueError(f"{MODULE}: diagnostic_records: diagnostic is malformed")
        decoded.append(Diagnostic(item["code"], item["target"], item["detail"]))
    return tuple(decoded)


@dataclass(frozen=True)
class VerificationResult:
    """``revisable=False`` marks a FAIL that release must block even on a revisable dimension."""

    verdict: Verdict
    diagnostics: tuple[Diagnostic, ...] = ()
    revisable: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.verdict, Verdict):
            raise TypeError(f"{MODULE}: verification_result: verdict must be a Verdict")
        if type(self.revisable) is not bool:
            raise TypeError(f"{MODULE}: verification_result: revisable must be True or False")
        if not self.revisable and self.verdict is not Verdict.FAIL:
            raise ValueError(f"{MODULE}: verification_result: only a FAIL can be not revisable")
        object.__setattr__(self, "diagnostics", _bounded_diagnostics(tuple(self.diagnostics)))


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


class NoRevocations:
    def is_revoked(self, tag: str) -> bool:
        return False


@dataclass(frozen=True)
class Receipt:
    subject_digest: str
    context_digest: str
    verifier_id: str
    verifier_version: str
    dimension_id: str
    verdict: Verdict
    issuer_id: str
    policy_version: str
    issued_at: datetime
    expires_at: datetime
    tag: str
    method: VerificationMethod = VerificationMethod.MODEL_BASED
    independent_of_generator: bool = False
    revisable: bool = True

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "subject_digest", self.subject_digest)
        require_nonempty_text(MODULE, "context_digest", self.context_digest)
        require_nonempty_text(MODULE, "verifier_id", self.verifier_id)
        require_nonempty_text(MODULE, "verifier_version", self.verifier_version)
        require_nonempty_text(MODULE, "dimension_id", self.dimension_id)
        require_nonempty_text(MODULE, "issuer_id", self.issuer_id)
        require_nonempty_text(MODULE, "policy_version", self.policy_version)

    @property
    def verifier_identity(self) -> tuple[str, str, str]:
        return (self.verifier_id, self.verifier_version, self.dimension_id)


@dataclass(frozen=True)
class SealedReceiptSet:
    run_id: str
    subject_digest: str
    receipts: tuple[Receipt, ...]
    sequence: int
    issued_at: datetime
    expires_at: datetime | None
    issuer_id: str
    tag: str

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "run_id", self.run_id)
        require_nonempty_text(MODULE, "subject_digest", self.subject_digest)
        require_nonempty_text(MODULE, "issuer_id", self.issuer_id)

    @property
    def receipt_tags(self) -> tuple[str, ...]:
        return tuple(sorted(receipt.tag for receipt in self.receipts))


def signed_set_bytes(sealed: SealedReceiptSet) -> bytes:
    fields = {
        "run_id": sealed.run_id,
        "subject_digest": sealed.subject_digest,
        "receipt_tags": list(sealed.receipt_tags),
        "sequence": sealed.sequence,
        "issued_at": sealed.issued_at.isoformat(),
        "expires_at": None if sealed.expires_at is None else sealed.expires_at.isoformat(),
        "issuer_id": sealed.issuer_id,
    }
    return RECEIPT_SET_DOMAIN + canonical_bytes(fields)


def signed_receipt_bytes(receipt: Receipt) -> bytes:
    fields = {
        "subject_digest": receipt.subject_digest,
        "context_digest": receipt.context_digest,
        "verifier_id": receipt.verifier_id,
        "verifier_version": receipt.verifier_version,
        "dimension_id": receipt.dimension_id,
        "verdict": str(receipt.verdict),
        "issuer_id": receipt.issuer_id,
        "policy_version": receipt.policy_version,
        "issued_at": receipt.issued_at.isoformat(),
        "expires_at": receipt.expires_at.isoformat(),
        "method": str(receipt.method),
        "independent_of_generator": receipt.independent_of_generator,
    }
    if receipt.revisable is not True:
        fields["revisable"] = receipt.revisable
    return RECEIPT_DOMAIN + canonical_bytes(fields)


def _signed_field_types_hold(receipt: Receipt) -> bool:
    return (
        type(receipt.verdict) is Verdict
        and type(receipt.method) is VerificationMethod
        and type(receipt.independent_of_generator) is bool
        and type(receipt.revisable) is bool
    )


def declared_method(verifier: object) -> VerificationMethod:
    """The declared method, or MODEL_BASED when the verifier declares none."""
    declared = declared_member(
        MODULE, verifier, "method", kind=VerificationMethod, need="a VerificationMethod"
    )
    return VerificationMethod.MODEL_BASED if declared is None else declared


def declared_independence(verifier: object) -> bool:
    """True only when the verifier declares ``independent_of_generator = True``."""
    declared = declared_member(
        MODULE, verifier, "independent_of_generator", kind=bool, need="True or False"
    )
    return declared is True


def declared_evidence_use(verifier: object) -> bool:
    """False only when the verifier declares ``uses_evidence = False``."""
    return (
        declared_member(MODULE, verifier, "uses_evidence", kind=bool, need="True or False")
        is not False
    )


def context_digest_of(evidence: Sequence[Snapshot]) -> str:
    joined = canonical_bytes([item.digest for item in evidence])
    return digest_of_bytes(joined)


EMPTY_CONTEXT = context_digest_of(())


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


def _signed_fingerprint(receipt: Receipt) -> tuple[object, ...] | None:
    texts = (
        receipt.tag,
        receipt.subject_digest,
        receipt.context_digest,
        receipt.verifier_id,
        receipt.verifier_version,
        receipt.dimension_id,
        receipt.issuer_id,
        receipt.policy_version,
    )
    if any(type(text) is not str for text in texts):
        return None
    times = (receipt.issued_at, receipt.expires_at)
    if any(type(at) is not datetime or type(at.tzinfo) not in _PLAIN_ZONES for at in times):
        return None
    return (
        *texts,
        receipt.verdict,
        receipt.method,
        receipt.independent_of_generator,
        receipt.revisable,
        *((at, at.utcoffset()) for at in times),
    )


@dataclass(frozen=True)
class _EvidenceRecord:
    digests: tuple[str, ...]
    expires_at: datetime


@dataclass
class _RunLedger:
    tags: dict[str, frozenset[str]] = field(default_factory=dict)
    latest: dict[str, int] = field(default_factory=dict)


class ReceiptAuthority:
    def __init__(
        self,
        *,
        issuer_id: str,
        verifier: SignatureVerifier,
        clock: Clock,
        qualified: frozenset[tuple[str, str, str]],
        policy_version: str,
        revocations: RevocationView | None = None,
        evidence_view: EvidenceView | None = None,
        open_runs: OpenRuns,
        max_evidence_records: int = DEFAULT_MAX_EVIDENCE_RECORDS,
        evidence_blind: frozenset[tuple[str, str, str]] = frozenset(),
    ) -> None:
        require_count(MODULE, "max_evidence_records", max_evidence_records, at_least=1)
        require_nonempty_text(MODULE, "issuer_id", issuer_id)
        require_nonempty_text(MODULE, "policy_version", policy_version)
        self._max_evidence_records = max_evidence_records
        self._open_runs = open_runs
        self._issuer_id = issuer_id
        self._verifier = verifier
        self._clock = clock
        self._qualified = qualified
        self._evidence_blind = evidence_blind
        self._policy_version = policy_version
        self._revocations: RevocationView = revocations or NoRevocations()
        self._evidence_view = evidence_view
        self._evidence_by_tag: dict[str, _EvidenceRecord] = {}
        self._ledger_lock = threading.Lock()
        self._authenticated: dict[str, tuple[object, ...]] = {}
        self._authenticated_lock = threading.Lock()
        self._sequence = 0

    def record_issued(
        self, receipt: Receipt, evidence_digests: tuple[str, ...], run_id: str | None
    ) -> None:
        if not _signed_field_types_hold(receipt):
            raise ReceiptRecordRefused("signature_invalid")
        if receipt.issuer_id != self._issuer_id:
            raise ReceiptRecordRefused("foreign_issuer")
        if not self._signature_holds(receipt):
            raise ReceiptRecordRefused("signature_invalid")
        if receipt.verifier_identity not in self._qualified:
            raise ReceiptRecordRefused("unqualified_verifier")
        with self._ledger_lock:
            keeps_evidence = self._evidence_view is not None
            if keeps_evidence:
                self._reserve_evidence_slot(receipt.tag)
            ledger = None if run_id is None else self._ledger_of(run_id, ReceiptRecordRefused)
            if keeps_evidence:
                self._evidence_by_tag[receipt.tag] = _EvidenceRecord(
                    evidence_digests, receipt.expires_at
                )
            if ledger is not None:
                recorded = ledger.tags.get(receipt.subject_digest, frozenset())
                ledger.tags[receipt.subject_digest] = recorded | {receipt.tag}

    def supersede(self, run_id: str, held: Receipt, newer: Receipt) -> None:
        if held.tag == newer.tag:
            return
        refusal = self._supersession_refusal(held, newer)
        if refusal is not None:
            raise ReceiptRecordRefused(refusal)
        with self._ledger_lock:
            ledger = self._ledger_of(run_id, ReceiptRecordRefused)
            recorded = ledger.tags.get(held.subject_digest, frozenset())
            if held.tag not in recorded or newer.tag not in recorded:
                raise ReceiptRecordRefused("not_recorded")
            ledger.tags[held.subject_digest] = recorded - {held.tag}

    def supersedes(self, held: Receipt, newer: Receipt) -> bool:
        """Whether ``newer`` is a later run of the same check that replaces ``held``."""
        return held.tag != newer.tag and self._supersession_refusal(held, newer) is None

    def _supersession_refusal(self, held: Receipt, newer: Receipt) -> str | None:
        if self.standing_of(held) not in _GENUINE_STANDINGS:
            return "held_not_genuine"
        if self.standing_of(newer) is not ReceiptState.VALID:
            return "newer_not_genuine"
        same_check = (
            held.subject_digest == newer.subject_digest
            and held.verifier_identity == newer.verifier_identity
        )
        if not same_check or newer.issued_at < held.issued_at:
            return "not_a_newer_check"
        replaceable = (
            held.verdict is Verdict.UNKNOWN
            or self._clock() >= held.expires_at
            or held.policy_version != self._policy_version
        )
        if not replaceable:
            return "still_standing"
        return None

    def _reserve_evidence_slot(self, tag: str) -> None:
        if tag in self._evidence_by_tag or len(self._evidence_by_tag) < self._max_evidence_records:
            return
        now = self._clock()
        for stale in [t for t, r in self._evidence_by_tag.items() if now >= r.expires_at]:
            del self._evidence_by_tag[stale]
        if len(self._evidence_by_tag) >= self._max_evidence_records:
            raise ReceiptRecordRefused(EVIDENCE_CAPACITY_EXCEEDED)

    def _ledger_of(self, run_id: str, refusal: type[Exception]) -> "_RunLedger":
        try:
            return self._open_runs.scope(run_id).state(LEDGER_OWNER, _RunLedger)
        except RunNotOpen as error:
            raise refusal(RefusalReason.RUN_NOT_OPEN) from error

    def _recorded_ledger(self, run_id: str) -> "_RunLedger | None":
        scope = self._open_runs.peek(run_id)
        return None if scope is None else scope.peek(LEDGER_OWNER)

    def prepare_seal(
        self,
        run_id: str,
        subject_digest: str,
        receipts: Sequence[Receipt],
        ttl: timedelta | None,
    ) -> SealedReceiptSet:
        unique = {receipt.tag: receipt for receipt in receipts}
        if any(self.state_of(receipt) is ReceiptState.FORGED for receipt in unique.values()):
            raise ReceiptSetRefused("forged_member")
        issued_at = self._clock()
        with self._ledger_lock:
            ledger = self._ledger_of(run_id, ReceiptSetRefused)
            recorded = ledger.tags.get(subject_digest, frozenset())
            if not set(unique) <= recorded:
                raise ReceiptSetRefused("foreign_member")
            if set(unique) != recorded:
                raise ReceiptSetRefused("incomplete")
            self._sequence += 1
            sequence = self._sequence
            ledger.latest[subject_digest] = sequence
        return SealedReceiptSet(
            run_id=run_id,
            subject_digest=subject_digest,
            receipts=tuple(sorted(unique.values(), key=lambda receipt: receipt.tag)),
            sequence=sequence,
            issued_at=issued_at,
            expires_at=None if ttl is None else issued_at + ttl,
            issuer_id=self._issuer_id,
            tag="",
        )

    @property
    def issuer_id(self) -> str:
        return self._issuer_id

    def check_sealed(
        self,
        sealed: SealedReceiptSet,
        *,
        run_id: str | None = None,
        subject_digest: str | None = None,
    ) -> SealedSetState:
        if sealed.issuer_id != self._issuer_id:
            return SealedSetState.SIGNATURE_INVALID
        if not self._set_signature_holds(sealed):
            return SealedSetState.SIGNATURE_INVALID
        if run_id is not None and sealed.run_id != run_id:
            return SealedSetState.RUN_MISMATCH
        if subject_digest is not None and sealed.subject_digest != subject_digest:
            return SealedSetState.SUBJECT_MISMATCH
        if sealed.expires_at is not None and self._clock() >= sealed.expires_at:
            return SealedSetState.EXPIRED
        with self._ledger_lock:
            ledger = self._recorded_ledger(sealed.run_id)
            latest = None if ledger is None else ledger.latest.get(sealed.subject_digest)
            recorded = (
                frozenset()
                if ledger is None
                else ledger.tags.get(sealed.subject_digest, frozenset())
            )
        if latest is None:
            return SealedSetState.LEDGER_MISSING
        if sealed.sequence < latest:
            return SealedSetState.STALE
        if set(sealed.receipt_tags) != recorded:
            return SealedSetState.INCOMPLETE
        return SealedSetState.VALID

    def now(self) -> datetime:
        return self._clock()

    def set_policy_version(self, policy_version: str) -> None:
        self._policy_version = policy_version

    def ignores_evidence(self, receipt: Receipt) -> bool:
        return (
            receipt.verifier_identity in self._evidence_blind
            and receipt.context_digest == EMPTY_CONTEXT
        )

    def state_of(self, receipt: Receipt) -> ReceiptState:
        standing = self.standing_of(receipt)
        if standing in _STATES_BEFORE_EXPIRY:
            return standing
        if self._clock() >= receipt.expires_at:
            return ReceiptState.EXPIRED
        if standing is not ReceiptState.VALID:
            return standing
        if self._evidence_view is not None and self._evidence_is_invalid(
            receipt, self._evidence_view
        ):
            return ReceiptState.EVIDENCE_INVALID
        return ReceiptState.VALID

    def standing_of(self, receipt: Receipt) -> ReceiptState:
        if not _signed_field_types_hold(receipt):
            return ReceiptState.FORGED
        if receipt.issuer_id != self._issuer_id:
            return ReceiptState.FORGED
        if not self._signature_holds(receipt):
            return ReceiptState.FORGED
        if receipt.policy_version != self._policy_version:
            return ReceiptState.POLICY_MISMATCH
        if receipt.verifier_identity not in self._qualified:
            return ReceiptState.UNQUALIFIED
        if self._revocations.is_revoked(receipt.tag):
            return ReceiptState.REVOKED
        return ReceiptState.VALID

    def _evidence_is_invalid(self, receipt: Receipt, view: EvidenceView) -> bool:
        with self._ledger_lock:
            record = self._evidence_by_tag.get(receipt.tag)
        if record is None:
            return True
        return any(view.status_of(digest) is not EvidenceStatus.FRESH for digest in record.digests)

    def _signature_holds(self, receipt: Receipt) -> bool:
        remembered = self._remembered_as(receipt)
        if remembered is not None:
            with self._authenticated_lock:
                if self._authenticated.get(receipt.tag) == remembered:
                    return True
        holds = payload_signature_holds(
            self._verifier, lambda: signed_receipt_bytes(receipt), receipt.tag
        )
        if holds and remembered is not None:
            with self._authenticated_lock:
                if len(self._authenticated) >= AUTHENTICATED_CACHE_SIZE:
                    del self._authenticated[next(iter(self._authenticated))]
                self._authenticated[receipt.tag] = remembered
        return holds

    def _remembered_as(self, receipt: Receipt) -> tuple[object, ...] | None:
        """The cache entry for the receipt under the key state now; None when not cacheable."""
        fingerprint = _signed_fingerprint(receipt)
        if fingerprint is None:
            return None
        key_state = key_state_of(self._verifier, receipt.tag)
        return None if key_state is None else (key_state, *fingerprint)

    def _set_signature_holds(self, sealed: SealedReceiptSet) -> bool:
        return payload_signature_holds(self._verifier, lambda: signed_set_bytes(sealed), sealed.tag)


__all__ = [
    "AUTHENTICATED_CACHE_SIZE",
    "DEFAULT_MAX_EVIDENCE_RECORDS",
    "Diagnostic",
    "DiagnosticRecords",
    "EMPTY_CONTEXT",
    "IssuanceLedger",
    "NoRevocations",
    "Receipt",
    "ReceiptAuthority",
    "ReceiptRecordRefused",
    "ReceiptSetRefused",
    "ReceiptState",
    "RevocationView",
    "SealedReceiptSet",
    "SealedSetState",
    "UnqualifiedVerifier",
    "Verdict",
    "VerificationCalls",
    "VerificationMethod",
    "VerificationResult",
    "Verifier",
    "context_digest_of",
    "declared_evidence_use",
    "declared_independence",
    "declared_method",
    "diagnostic_record_key",
    "diagnostics_from_record",
    "diagnostics_record",
    "signed_receipt_bytes",
    "signed_set_bytes",
]
