from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import NewType, Protocol

from motif.agent.core.checks import require_nonempty_text, require_text
from motif.agent.core.digest import canonical_bytes
from motif.agent.core.mediation.permission_value import Permission, permissions_to_json
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import SignatureVerifier, signature_holds

MODULE = "core/mediation/principal.py"

MAX_DELEGATION_DEPTH = 4
DEFAULT_REPLAY_MAX_ENTRIES = 65_536
MAX_REPLAY_ENTRY_BYTES = 512
REPLAY_KEY_SEPARATOR = ":"

TenantId = NewType("TenantId", str)


class DelegationError(Exception): ...


def require_tenant_id(module: str, field: str, value: object) -> TenantId:
    """The value as a tenant id; any string is one, including the empty unspecified tenant."""
    return TenantId(require_text(module, field, value))


@dataclass(frozen=True)
class PrincipalRef:
    kind: str
    id: str

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "kind", self.kind)
        require_nonempty_text(MODULE, "id", self.id)


class AllowedDelegations:
    def __init__(
        self,
        edges: Mapping[PrincipalRef, Iterable[PrincipalRef]],
        roots: Iterable[PrincipalRef] | None = None,
    ) -> None:
        self._edges = {parent: frozenset(children) for parent, children in edges.items()}
        self._roots = None if roots is None else frozenset(roots)

    def permits(self, parent: PrincipalRef, child: PrincipalRef) -> bool:
        return child in self._edges.get(parent, frozenset())

    def may_start_chain(self, agent: PrincipalRef) -> bool:
        return self._roots is None or agent in self._roots


@dataclass(frozen=True)
class SignedDelegation:
    requester: PrincipalRef
    parent: PrincipalRef
    child: PrincipalRef
    tenant_id: str
    scope: frozenset[Permission] | None
    not_before: datetime
    expires_at: datetime
    nonce: str
    issuer_id: str
    tag: str = ""

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "nonce", self.nonce)
        require_nonempty_text(MODULE, "issuer_id", self.issuer_id)
        require_tenant_id(MODULE, "tenant_id", self.tenant_id)


def principal_to_json(principal: PrincipalRef) -> list[str]:
    return [principal.kind, principal.id]


def delegation_payload(proof: SignedDelegation) -> bytes:
    scope = None if proof.scope is None else permissions_to_json(proof.scope)
    fields = {
        "kind": "delegation_proof",
        "requester": principal_to_json(proof.requester),
        "parent": principal_to_json(proof.parent),
        "child": principal_to_json(proof.child),
        "tenant_id": proof.tenant_id,
        "scope": scope,
        "not_before": proof.not_before.isoformat(),
        "expires_at": proof.expires_at.isoformat(),
        "nonce": proof.nonce,
        "issuer_id": proof.issuer_id,
    }
    return canonical_bytes(fields)


class AdmitRefusal(StrEnum):
    REPLAYED = "replayed"
    STATE_FAILED = "state_failed"
    CLOCK_REGRESSED = "clock_regressed"
    UNENCODABLE = "unencodable_request"
    CAPACITY = "capacity_exceeded"
    ENTRY_TOO_LARGE = "entry_too_large"


REPLAY_REFUSAL_REASONS: Mapping[AdmitRefusal, RefusalReason] = MappingProxyType(
    {
        AdmitRefusal.REPLAYED: RefusalReason.DELEGATION_REPLAYED,
        AdmitRefusal.STATE_FAILED: RefusalReason.DELEGATION_REPLAY_STATE_FAILED,
        AdmitRefusal.CLOCK_REGRESSED: RefusalReason.DELEGATION_REPLAY_CLOCK_REGRESSED,
        AdmitRefusal.UNENCODABLE: RefusalReason.DELEGATION_REPLAY_UNENCODABLE,
        AdmitRefusal.CAPACITY: RefusalReason.DELEGATION_REPLAY_CAPACITY_EXCEEDED,
        AdmitRefusal.ENTRY_TOO_LARGE: RefusalReason.DELEGATION_REPLAY_ENTRY_TOO_LARGE,
    }
)


def replay_entry_fits(key: str, run_id: str) -> bool:
    size = len(key.encode("utf-8", "surrogatepass")) + len(run_id.encode("utf-8", "surrogatepass"))
    return size <= MAX_REPLAY_ENTRY_BYTES


class ReplayGuard(Protocol):
    durable: bool

    def admit(self, key: str, run_id: str, expires_at: datetime) -> AdmitRefusal | None: ...


@dataclass(frozen=True)
class PrincipalContext:
    requester: PrincipalRef
    actor: PrincipalRef
    service: PrincipalRef
    tenant_id: str
    delegation_chain: tuple[PrincipalRef, ...] = ()
    delegation_proofs: tuple[SignedDelegation, ...] = ()

    def __post_init__(self) -> None:
        require_tenant_id(MODULE, "tenant_id", self.tenant_id)

    @property
    def agents(self) -> tuple[PrincipalRef, ...]:
        return (*self.delegation_chain, self.actor)

    def delegate(self, child: PrincipalRef, allowed: AllowedDelegations) -> "PrincipalContext":
        extended = replace(self, actor=child, delegation_chain=(*self.delegation_chain, self.actor))
        reason = delegation_violation(extended, allowed)
        if reason is not None:
            raise DelegationError(f"{MODULE}: delegation: {self.actor.id} -> {child.id}: {reason}")
        return extended


def delegation_violation(
    principal: PrincipalContext, allowed: AllowedDelegations | None = None
) -> str | None:
    agents = principal.agents
    if len(set(agents)) != len(agents):
        return RefusalReason.DELEGATION_CYCLE
    if len(principal.delegation_chain) > MAX_DELEGATION_DEPTH:
        return RefusalReason.DELEGATION_TOO_DEEP
    if allowed is None:
        return None
    if not allowed.may_start_chain(agents[0]):
        return RefusalReason.DELEGATION_CHAIN_MISSING
    for parent, child in zip(agents, agents[1:], strict=False):
        if not allowed.permits(parent, child):
            return RefusalReason.DELEGATION_NOT_ALLOWED
    return None


class DelegationProofVerifier:
    def __init__(
        self,
        issuers: Mapping[str, SignatureVerifier],
        clock: Clock,
        roots: Iterable[PrincipalRef] | None = None,
        replay_guard: ReplayGuard | None = None,
    ) -> None:
        ambiguous = sorted(issuer for issuer in issuers if REPLAY_KEY_SEPARATOR in issuer)
        if ambiguous:
            raise ValueError(
                f"{MODULE}: issuers: {ambiguous} contain '{REPLAY_KEY_SEPARATOR}', which "
                "separates the issuer from the nonce in replay keys; rename them"
            )
        self._issuers = dict(issuers)
        self._clock = clock
        self._roots = None if roots is None else frozenset(roots)
        self._replay_guard = replay_guard

    @property
    def replay_guard(self) -> ReplayGuard | None:
        return self._replay_guard

    def violation(self, principal: PrincipalContext, run_id: str = "") -> str | None:
        try:
            return self._violation(principal, run_id)
        except Exception:  # noqa: BLE001 -- an unverifiable proof counts as unproven (fails closed)
            return RefusalReason.DELEGATION_UNPROVEN

    def scope_of(self, principal: PrincipalContext) -> frozenset[Permission] | None:
        scope: frozenset[Permission] | None = None
        for proof in principal.delegation_proofs:
            if proof.scope is not None:
                scope = proof.scope if scope is None else scope & proof.scope
        return scope

    def _violation(self, principal: PrincipalContext, run_id: str) -> str | None:
        agents = principal.agents
        if self._roots is not None and agents[0] not in self._roots:
            return RefusalReason.DELEGATION_CHAIN_MISSING
        hops = list(zip(agents, agents[1:], strict=False))
        proofs = principal.delegation_proofs
        if len(proofs) != len(hops):
            return RefusalReason.DELEGATION_UNPROVEN
        ceiling: frozenset[Permission] | None = None
        for (parent, child), proof in zip(hops, proofs, strict=True):
            reason = self._hop_violation(principal, parent, child, proof, ceiling=ceiling)
            if reason is not None:
                return reason
            ceiling = proof.scope
        return self._replay_violation(proofs, run_id)

    def _hop_violation(
        self,
        principal: PrincipalContext,
        parent: PrincipalRef,
        child: PrincipalRef,
        proof: SignedDelegation,
        *,
        ceiling: frozenset[Permission] | None,
    ) -> str | None:
        bound = (proof.requester, proof.parent, proof.child, proof.tenant_id)
        if bound != (principal.requester, parent, child, principal.tenant_id):
            return RefusalReason.DELEGATION_UNPROVEN
        verifier = self._issuers.get(proof.issuer_id)
        if verifier is None:
            return RefusalReason.DELEGATION_UNPROVEN
        if not signature_holds(verifier, delegation_payload(proof), proof.tag):
            return RefusalReason.DELEGATION_PROOF_FORGED
        now = self._clock()
        if now < proof.not_before:
            return RefusalReason.DELEGATION_PROOF_NOT_YET_VALID
        if now >= proof.expires_at:
            return RefusalReason.DELEGATION_PROOF_EXPIRED
        if ceiling is not None and (proof.scope is None or not proof.scope <= ceiling):
            return RefusalReason.DELEGATION_SCOPE_ESCALATION
        return None

    def _replay_violation(self, proofs: tuple[SignedDelegation, ...], run_id: str) -> str | None:
        if self._replay_guard is None:
            return None
        for proof in proofs:
            key = f"{proof.issuer_id}{REPLAY_KEY_SEPARATOR}{proof.nonce}"
            refusal = self._replay_guard.admit(key, run_id, proof.expires_at)
            if refusal is not None:
                return REPLAY_REFUSAL_REASONS[refusal]
        return None


__all__ = [
    "AdmitRefusal",
    "AllowedDelegations",
    "DEFAULT_REPLAY_MAX_ENTRIES",
    "DelegationError",
    "DelegationProofVerifier",
    "MAX_DELEGATION_DEPTH",
    "PrincipalContext",
    "PrincipalRef",
    "ReplayGuard",
    "SignedDelegation",
    "TenantId",
    "delegation_payload",
    "delegation_violation",
    "principal_to_json",
    "replay_entry_fits",
    "require_tenant_id",
]
