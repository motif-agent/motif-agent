from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from motif.agent.kernel.checks import declared_member, require_nonempty_text
from motif.agent.kernel.digest import Snapshot, canonical_bytes, digest_of_bytes
from motif.agent.kernel.text import shortened

MODULE = "kernel/receipts.py"


MAX_DIAGNOSTICS = 10


MAX_DIAGNOSTIC_FIELD_LENGTH = 200


OMITTED_DIAGNOSTICS_CODE = "diagnostics_omitted"


RECEIPT_DOMAIN = b"receipt:"


RECEIPT_SET_DOMAIN = b"receipt-set:"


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


__all__ = [
    "Diagnostic",
    "EMPTY_CONTEXT",
    "NoRevocations",
    "Receipt",
    "ReceiptRecordRefused",
    "ReceiptSetRefused",
    "ReceiptState",
    "SealedReceiptSet",
    "SealedSetState",
    "UnqualifiedVerifier",
    "Verdict",
    "VerificationMethod",
    "VerificationResult",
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
