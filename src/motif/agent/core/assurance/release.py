import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    Receipt,
    ReceiptAuthority,
    ReceiptState,
    SealedReceiptSet,
    SealedSetState,
    Verdict,
    VerificationMethod,
)
from motif.agent.core.digest import Snapshot, digest_of_bytes, strict_json

MODULE = "core/assurance/release.py"
UNSEALED_REASON = "receipt_set_unsealed"
_UNREFERENCED_DIMENSION = "unreferenced_dimension"
UNAUTHENTICATED_REASON_PREFIX = "receipt_set_unauthenticated:"


class ReleaseDecision(StrEnum):
    RELEASE = "release"
    ABSTAIN = "abstain"
    BLOCK = "block"
    REVISE = "revise"
    HUMAN_REVIEW = "human_review"


_WITHHOLDING_PRIORITY = (
    ReleaseDecision.BLOCK,
    ReleaseDecision.HUMAN_REVIEW,
    ReleaseDecision.REVISE,
    ReleaseDecision.ABSTAIN,
)

_ALL_METHODS = frozenset(VerificationMethod)


class _ReasonKind(StrEnum):
    FAILED = "failed"
    UNKNOWN = "unknown"
    MISSING_RECEIPT = "missing_receipt"
    INSUFFICIENT_ASSURANCE = "insufficient_assurance"
    HUMAN_REVIEW = "human_review"
    FORGED_RECEIPT = "forged_receipt"
    SUBJECT_MISMATCH = "subject_mismatch"
    INVALID_RECEIPT = "invalid_receipt"
    EVIDENCE_MISMATCH = "evidence_mismatch"

    @property
    def shortfall(self) -> bool:
        return self in _SHORTFALL_KINDS


# Why: a shortfall is verification that did not reach the policy; an unenforced release lets
# it through, while a forged, mismatched or invalid receipt is never let through.
_SHORTFALL_KINDS = frozenset(
    {
        _ReasonKind.FAILED,
        _ReasonKind.UNKNOWN,
        _ReasonKind.MISSING_RECEIPT,
        _ReasonKind.INSUFFICIENT_ASSURANCE,
        _ReasonKind.HUMAN_REVIEW,
    }
)
_SHORTFALL_PREFIXES = tuple(sorted(f"{kind}:" for kind in _SHORTFALL_KINDS))


@dataclass(frozen=True)
class Requirement:
    dimension: str
    methods: frozenset[VerificationMethod] = _ALL_METHODS
    require_independent: bool = False
    max_age: timedelta | None = None

    def __post_init__(self) -> None:
        if not self.methods:
            raise ValueError(f"{MODULE}: requirement: methods for '{self.dimension}' is empty")
        if self.max_age is not None and self.max_age <= timedelta(0):
            raise ValueError(f"{MODULE}: requirement: max_age for '{self.dimension}' must be > 0")

    @property
    def requires_human(self) -> bool:
        return self.methods == frozenset({VerificationMethod.HUMAN})


@dataclass(frozen=True)
class AllOf:
    items: "tuple[RequirementNode, ...]"

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(self.items))
        if not self.items:
            raise ValueError(f"{MODULE}: all_of: items is empty")


@dataclass(frozen=True)
class AnyOf:
    items: "tuple[RequirementNode, ...]"

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(self.items))
        if not self.items:
            raise ValueError(f"{MODULE}: any_of: items is empty")


RequirementNode = Requirement | AllOf | AnyOf


def dimensions_of(node: RequirementNode) -> frozenset[str]:
    if isinstance(node, Requirement):
        return frozenset({node.dimension})
    return frozenset[str]().union(*(dimensions_of(item) for item in node.items))


@dataclass(frozen=True)
class ReleasePolicy:
    required_dimensions: frozenset[str] = frozenset()
    accepted_not_applicable: frozenset[str] = frozenset()
    requirements: frozenset[RequirementNode] = frozenset()
    revisable_dimensions: frozenset[str] = frozenset()
    human_review_dimensions: frozenset[str] = frozenset()

    @property
    def referenced_dimensions(self) -> frozenset[str]:
        return self.required_dimensions.union(*(dimensions_of(node) for node in self.requirements))


DEFAULT_STATUS_MAP: Mapping[ReleaseDecision, int] = MappingProxyType(
    {
        ReleaseDecision.RELEASE: 200,
        ReleaseDecision.REVISE: 422,
        ReleaseDecision.BLOCK: 422,
        ReleaseDecision.ABSTAIN: 422,
        ReleaseDecision.HUMAN_REVIEW: 202,
    }
)


@dataclass(frozen=True)
class ReleaseResult:
    decision: ReleaseDecision
    content: bytes | None
    reason: str
    diagnostics: tuple[Diagnostic, ...] = ()
    unenforced: ReleaseDecision | None = None

    @property
    def value(self) -> Any:
        return None if self.content is None else strict_json(self.content)

    def to_response(
        self, status_map: Mapping[ReleaseDecision, int] | None = None
    ) -> tuple[int, dict[str, Any]]:
        statuses = (
            DEFAULT_STATUS_MAP if status_map is None else {**DEFAULT_STATUS_MAP, **status_map}
        )
        body: dict[str, Any] = {"decision": self.decision.value, "reason": self.reason}
        if self.decision is ReleaseDecision.RELEASE:
            body["value"] = self.value
        elif self.decision is not ReleaseDecision.HUMAN_REVIEW:
            body["diagnostics"] = [diagnostic.code for diagnostic in self.diagnostics]
        return statuses[self.decision], body


def is_shortfall_reason(reason: str) -> bool:
    return reason.startswith(_SHORTFALL_PREFIXES)


@dataclass(frozen=True)
class _Unmet:
    decision: ReleaseDecision
    kind: _ReasonKind
    detail: str
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def reason(self) -> str:
        return f"{self.kind}:{self.detail}"


def _withheld(
    decision: ReleaseDecision, reason: str, diagnostics: tuple[Diagnostic, ...] = ()
) -> ReleaseResult:
    return ReleaseResult(decision, None, reason, diagnostics)


def _remembered(
    found: dict[int, ReceiptState], receipt: Receipt, read: Callable[[Receipt], ReceiptState]
) -> ReceiptState:
    key = id(receipt)
    if key not in found:
        found[key] = read(receipt)
    return found[key]


def _ranked(unmet: _Unmet) -> tuple[int, bool, str]:
    # Within one decision a forged or mismatched receipt outranks a verification shortfall, so
    # an unenforced release, which lets shortfalls through, never lets it through by sorting.
    return _WITHHOLDING_PRIORITY.index(unmet.decision), unmet.kind.shortfall, unmet.reason


def _strongest(unmet: Sequence[_Unmet]) -> _Unmet:
    return min(unmet, key=_ranked)


ForgeryObserver = Callable[[Receipt, str], None]
SetRejectionObserver = Callable[[str, str], None]
DiagnosticsByReceipt = Mapping[Receipt, tuple[Diagnostic, ...]]

_SATISFYING = frozenset({Verdict.PASS, Verdict.NOT_APPLICABLE})


class ReleaseGate:
    def __init__(
        self,
        authority: ReceiptAuthority,
        on_forgery: ForgeryObserver | None = None,
        *,
        require_sealed: bool = False,
        on_set_rejected: SetRejectionObserver | None = None,
        diagnostics: DiagnosticsByReceipt | None = None,
    ) -> None:
        self._authority = authority
        self._on_forgery = on_forgery
        self._require_sealed = require_sealed
        self._on_set_rejected = on_set_rejected
        self._diagnostics = diagnostics

    def release_sealed(
        self,
        candidate: Snapshot,
        sealed: SealedReceiptSet,
        policy: ReleasePolicy,
        *,
        run_id: str | None = None,
        context_digest: str | None = None,
    ) -> ReleaseResult:
        if digest_of_bytes(candidate.content) != candidate.digest:
            return _withheld(ReleaseDecision.BLOCK, "snapshot_corrupt")
        state = self._authority.check_sealed(sealed, run_id=run_id, subject_digest=candidate.digest)
        if state is not SealedSetState.VALID:
            return self._reject_set(UNAUTHENTICATED_REASON_PREFIX + str(state), candidate)
        return self._evaluate(
            candidate, sealed.receipts, policy, sealed=True, context_digest=context_digest
        )

    def release(
        self,
        candidate: Snapshot,
        receipts: Sequence[Receipt],
        policy: ReleasePolicy,
        *,
        context_digest: str | None = None,
    ) -> ReleaseResult:
        if digest_of_bytes(candidate.content) != candidate.digest:
            return _withheld(ReleaseDecision.BLOCK, "snapshot_corrupt")
        if self._require_sealed:
            return self._reject_set(UNSEALED_REASON, candidate)
        return self._evaluate(
            candidate, receipts, policy, sealed=False, context_digest=context_digest
        )

    def _reject_set(self, reason: str, candidate: Snapshot) -> ReleaseResult:
        if self._on_set_rejected is not None:
            try:
                self._on_set_rejected(reason, candidate.digest)
            except Exception:
                logging.getLogger(__name__).warning(
                    f"{MODULE}: reject_set: set rejection observer failed",
                    exc_info=True,
                )
        return _withheld(ReleaseDecision.ABSTAIN, reason)

    def _evaluate(
        self,
        candidate: Snapshot,
        receipts: Sequence[Receipt],
        policy: ReleasePolicy,
        *,
        sealed: bool,
        context_digest: str | None,
    ) -> ReleaseResult:
        evaluation = _Evaluation(
            self._authority,
            candidate,
            receipts,
            policy,
            on_forgery=self._on_forgery,
            diagnostics=self._diagnostics,
            every_member_must_be_authentic=sealed,
            context_digest=context_digest,
        )
        unmet = evaluation.unmet()
        if unmet:
            strongest = _strongest(unmet)
            return _withheld(strongest.decision, strongest.reason, strongest.diagnostics)
        return ReleaseResult(ReleaseDecision.RELEASE, candidate.content, "ok")


class _Evaluation:
    def __init__(
        self,
        authority: ReceiptAuthority,
        candidate: Snapshot,
        receipts: Sequence[Receipt],
        policy: ReleasePolicy,
        *,
        on_forgery: ForgeryObserver | None,
        diagnostics: DiagnosticsByReceipt | None,
        every_member_must_be_authentic: bool,
        context_digest: str | None,
    ) -> None:
        self._context_digest = context_digest
        self._every_member_must_be_authentic = every_member_must_be_authentic
        self._on_forgery = on_forgery
        self._diagnostics = diagnostics
        self._authority = authority
        self._candidate = candidate
        self._receipts = receipts
        self._policy = policy
        self._states: dict[int, ReceiptState] = {}
        self._standings: dict[int, ReceiptState] = {}
        self._by_dimension: dict[str, list[Receipt]] = {}
        for receipt in receipts:
            self._by_dimension.setdefault(receipt.dimension_id, []).append(receipt)

    def unmet(self) -> list[_Unmet]:
        roots: list[RequirementNode] = [
            Requirement(dimension) for dimension in sorted(self._policy.required_dimensions)
        ]
        roots.extend(self._policy.requirements)
        found: list[_Unmet | None] = list(self._forgeries())
        found += [self._failure_of(d) for d in sorted(self._policy.referenced_dimensions)]
        found.extend(self._node_unmet(root) for root in roots)
        return [item for item in found if item is not None]

    def _forgeries(self) -> list[_Unmet]:
        referenced = self._policy.referenced_dimensions
        forged = [
            r
            for r in self._receipts
            if (self._every_member_must_be_authentic or r.dimension_id in referenced)
            and self._state_of(r) is ReceiptState.FORGED
        ]
        for receipt in forged:
            self._observe(receipt)
        return [
            _Unmet(
                ReleaseDecision.BLOCK,
                _ReasonKind.FORGED_RECEIPT,
                r.dimension_id if r.dimension_id in referenced else _UNREFERENCED_DIMENSION,
            )
            for r in forged
        ]

    def _observe(self, receipt: Receipt) -> None:
        if self._on_forgery is None:
            return
        try:
            self._on_forgery(receipt, self._candidate.digest)
        except Exception:
            logging.getLogger(__name__).warning(
                f"{MODULE}: observe: forgery observer failed", exc_info=True
            )

    def _state_of(self, receipt: Receipt) -> ReceiptState:
        return _remembered(self._states, receipt, self._authority.state_of)

    def _standing_of(self, receipt: Receipt) -> ReceiptState:
        return _remembered(self._standings, receipt, self._authority.standing_of)

    def _about_candidate_in(self, dimension: str) -> list[Receipt]:
        return [
            r
            for r in self._by_dimension.get(dimension, ())
            if r.subject_digest == self._candidate.digest
        ]

    def _valid_in(self, dimension: str) -> list[Receipt]:
        return [
            r
            for r in self._about_candidate_in(dimension)
            if self._state_of(r) is ReceiptState.VALID
        ]

    def _standing_in(self, dimension: str, verdict: Verdict) -> list[Receipt]:
        return [
            r
            for r in self._about_candidate_in(dimension)
            if r.verdict is verdict and self._standing_of(r) is ReceiptState.VALID
        ]

    def _failure_of(self, dimension: str) -> _Unmet | None:
        failed = self._standing_in(dimension, Verdict.FAIL)
        if not failed:
            return None
        revisable = dimension in self._policy.revisable_dimensions and all(
            r.revisable for r in failed
        )
        decision = ReleaseDecision.REVISE if revisable else ReleaseDecision.BLOCK
        return _Unmet(decision, _ReasonKind.FAILED, dimension, self._diagnostics_in(failed))

    def _diagnostics_in(self, receipts: list[Receipt]) -> tuple[Diagnostic, ...]:
        if self._diagnostics is None:
            return ()
        ordered = sorted(receipts, key=lambda r: (r.verifier_identity, r.tag))
        found: dict[Diagnostic, None] = {}
        for receipt in ordered:
            try:
                found.update(dict.fromkeys(self._diagnostics.get(receipt, ())))
            except Exception:
                logging.getLogger(__name__).warning(
                    f"{MODULE}: diagnostics: diagnostics lookup failed",
                    exc_info=True,
                )
                return ()
        return tuple(found)

    def _node_unmet(self, node: RequirementNode) -> _Unmet | None:
        if isinstance(node, Requirement):
            return self._requirement_unmet(node)
        results = [self._node_unmet(item) for item in node.items]
        unmet = [item for item in results if item is not None]
        if isinstance(node, AllOf):
            return _strongest(unmet) if unmet else None
        return None if len(unmet) < len(results) else _strongest(unmet)

    def _requirement_unmet(self, requirement: Requirement) -> _Unmet | None:
        dimension = requirement.dimension
        in_dimension = self._by_dimension.get(dimension, [])
        matching = self._about_candidate_in(dimension)
        needs_human = (
            requirement.requires_human and dimension in self._policy.human_review_dimensions
        )
        if not in_dimension:
            return self._shortfall(
                dimension, escalate=needs_human, kind=_ReasonKind.MISSING_RECEIPT
            )
        if not matching:
            return _Unmet(ReleaseDecision.BLOCK, _ReasonKind.SUBJECT_MISMATCH, dimension)
        escalate_undecided = dimension in self._policy.human_review_dimensions
        undecided = self._standing_in(dimension, Verdict.UNKNOWN)
        if undecided:
            return self._shortfall(
                dimension,
                escalate=escalate_undecided,
                kind=_ReasonKind.UNKNOWN,
                diagnostics=self._diagnostics_in(undecided),
            )
        valid = self._valid_in(dimension)
        if not valid:
            states = sorted({str(self._state_of(r)) for r in matching})
            return _Unmet(
                ReleaseDecision.ABSTAIN, _ReasonKind.INVALID_RECEIPT, f"{dimension}:{states}"
            )
        qualifying = [r for r in valid if self._meets_attributes(r, requirement)]
        eligible = [r for r in qualifying if self._about_release_evidence(r)]
        if any(r.verdict is Verdict.PASS for r in eligible):
            return None
        if any(r.verdict is Verdict.NOT_APPLICABLE for r in eligible):
            if dimension in self._policy.accepted_not_applicable:
                return None
            return self._shortfall(dimension, escalate=escalate_undecided, kind=_ReasonKind.UNKNOWN)
        if any(r.verdict in _SATISFYING for r in qualifying):
            return _Unmet(ReleaseDecision.ABSTAIN, _ReasonKind.EVIDENCE_MISMATCH, dimension)
        return self._shortfall(
            dimension, escalate=needs_human, kind=_ReasonKind.INSUFFICIENT_ASSURANCE
        )

    def _about_release_evidence(self, receipt: Receipt) -> bool:
        if self._context_digest is None:
            return True
        if receipt.context_digest == self._context_digest:
            return True
        return self._authority.ignores_evidence(receipt)

    def _shortfall(
        self,
        dimension: str,
        *,
        escalate: bool,
        kind: _ReasonKind,
        diagnostics: tuple[Diagnostic, ...] = (),
    ) -> _Unmet:
        if escalate:
            return _Unmet(
                ReleaseDecision.HUMAN_REVIEW, _ReasonKind.HUMAN_REVIEW, dimension, diagnostics
            )
        return _Unmet(ReleaseDecision.ABSTAIN, kind, dimension, diagnostics)

    def _meets_attributes(self, receipt: Receipt, requirement: Requirement) -> bool:
        if receipt.method not in requirement.methods:
            return False
        if requirement.require_independent and not receipt.independent_of_generator:
            return False
        if requirement.max_age is None:
            return True
        return self._authority.now() - receipt.issued_at <= requirement.max_age


__all__ = [
    "AllOf",
    "AnyOf",
    "DEFAULT_STATUS_MAP",
    "DiagnosticsByReceipt",
    "ForgeryObserver",
    "ReleaseDecision",
    "ReleaseGate",
    "ReleasePolicy",
    "ReleaseResult",
    "Requirement",
    "RequirementNode",
    "SetRejectionObserver",
    "UNAUTHENTICATED_REASON_PREFIX",
    "dimensions_of",
    "is_shortfall_reason",
]
