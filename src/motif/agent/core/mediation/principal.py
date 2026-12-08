import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from motif.agent.core.mediation.permission_value import Permission, permissions_to_json
from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import SignatureVerifier, canonical_bytes, signature_holds

MAX_DELEGATION_DEPTH = 4


class DelegationError(Exception): ...


@dataclass(frozen=True)
class PrincipalRef:
    kind: str
    id: str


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


DEFAULT_REPLAY_MAX_ENTRIES = 65_536
MAX_REPLAY_ENTRY_BYTES = 512


class AdmitRefusal(StrEnum):
    REPLAYED = "replayed"
    STATE_FAILED = "state_failed"
    CLOCK_REGRESSED = "clock_regressed"
    UNENCODABLE = "unencodable_request"
    CAPACITY = "capacity_exceeded"
    ENTRY_TOO_LARGE = "entry_too_large"


def replay_entry_fits(key: str, run_id: str) -> bool:
    size = len(key.encode("utf-8", "surrogatepass")) + len(run_id.encode("utf-8", "surrogatepass"))
    return size <= MAX_REPLAY_ENTRY_BYTES


def require_replay_limits(module: str, max_entries: int) -> None:
    if max_entries < 1:
        raise ValueError(f"{module}: max_entries: must be at least 1")


class ReplayGuard(Protocol):
    durable: bool

    def admit(self, key: str, run_id: str, expires_at: datetime) -> AdmitRefusal | None: ...


class InMemoryReplayGuard:
    durable = False

    def __init__(
        self,
        clock: Clock,
        *,
        max_entries: int = DEFAULT_REPLAY_MAX_ENTRIES,
    ) -> None:
        require_replay_limits("core/mediation/principal.py", max_entries)
        self._clock = clock
        self._max_entries = max_entries
        self._bound: dict[str, tuple[str, datetime]] = {}
        self._lock = threading.Lock()

    def admit(self, key: str, run_id: str, expires_at: datetime) -> AdmitRefusal | None:
        with self._lock:
            if not replay_entry_fits(key, run_id):
                return AdmitRefusal.ENTRY_TOO_LARGE
            now = self._clock()
            bound = self._bound.get(key)
            if bound is not None and now < bound[1]:
                return None if bound[0] == run_id else AdmitRefusal.REPLAYED
            if bound is None and len(self._bound) >= self._max_entries:
                self._bound = {k: v for k, v in self._bound.items() if now < v[1]}
                if len(self._bound) >= self._max_entries:
                    return AdmitRefusal.CAPACITY
            self._bound[key] = (run_id, expires_at)
            return None


@dataclass(frozen=True)
class PrincipalContext:
    requester: PrincipalRef
    actor: PrincipalRef
    service: PrincipalRef
    tenant_id: str
    delegation_chain: tuple[PrincipalRef, ...] = ()
    delegation_proofs: tuple[SignedDelegation, ...] = ()

    @property
    def agents(self) -> tuple[PrincipalRef, ...]:
        return (*self.delegation_chain, self.actor)

    def delegate(self, child: PrincipalRef, allowed: AllowedDelegations) -> "PrincipalContext":
        extended = replace(self, actor=child, delegation_chain=(*self.delegation_chain, self.actor))
        reason = delegation_violation(extended, allowed)
        if reason is not None:
            raise DelegationError(
                f"core/mediation/principal.py: delegation: {self.actor.id} -> {child.id}: {reason}"
            )
        return extended


def delegation_violation(
    principal: PrincipalContext, allowed: AllowedDelegations | None = None
) -> str | None:
    agents = principal.agents
    if len(set(agents)) != len(agents):
        return "delegation_cycle"
    if len(principal.delegation_chain) > MAX_DELEGATION_DEPTH:
        return "delegation_too_deep"
    if allowed is None:
        return None
    if not allowed.may_start_chain(agents[0]):
        return "delegation_chain_missing"
    for parent, child in zip(agents, agents[1:], strict=False):
        if not allowed.permits(parent, child):
            return "delegation_not_allowed"
    return None


REPLAY_KEY_SEPARATOR = ":"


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
                f"core/mediation/principal.py: issuers: {ambiguous} contain "
                f"'{REPLAY_KEY_SEPARATOR}', "
                "which separates the issuer from the nonce in replay keys; rename them"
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
        except Exception:  # noqa: BLE001
            return "delegation_unproven"

    def scope_of(self, principal: PrincipalContext) -> frozenset[Permission] | None:
        scope: frozenset[Permission] | None = None
        for proof in principal.delegation_proofs:
            if proof.scope is not None:
                scope = proof.scope if scope is None else scope & proof.scope
        return scope

    def _violation(self, principal: PrincipalContext, run_id: str) -> str | None:
        agents = principal.agents
        if self._roots is not None and agents[0] not in self._roots:
            return "delegation_chain_missing"
        hops = list(zip(agents, agents[1:], strict=False))
        proofs = principal.delegation_proofs
        if len(proofs) != len(hops):
            return "delegation_unproven"
        ceiling: frozenset[Permission] | None = None
        for (parent, child), proof in zip(hops, proofs, strict=True):
            reason = self._hop_violation(principal, parent, child, proof, ceiling)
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
        ceiling: frozenset[Permission] | None,
    ) -> str | None:
        bound = (proof.requester, proof.parent, proof.child, proof.tenant_id)
        if bound != (principal.requester, parent, child, principal.tenant_id):
            return "delegation_unproven"
        verifier = self._issuers.get(proof.issuer_id)
        if verifier is None:
            return "delegation_unproven"
        if not signature_holds(verifier, delegation_payload(proof), proof.tag):
            return "delegation_proof_forged"
        now = self._clock()
        if now < proof.not_before:
            return "delegation_proof_not_yet_valid"
        if now >= proof.expires_at:
            return "delegation_proof_expired"
        if ceiling is not None and (proof.scope is None or not proof.scope <= ceiling):
            return "delegation_scope_escalation"
        return None

    def _replay_violation(self, proofs: tuple[SignedDelegation, ...], run_id: str) -> str | None:
        if self._replay_guard is None:
            return None
        for proof in proofs:
            key = f"{proof.issuer_id}{REPLAY_KEY_SEPARATOR}{proof.nonce}"
            refusal = self._replay_guard.admit(key, run_id, proof.expires_at)
            if refusal is AdmitRefusal.CAPACITY:
                return "delegation_replay_capacity_exceeded"
            if refusal is AdmitRefusal.ENTRY_TOO_LARGE:
                return "delegation_replay_entry_too_large"
            if refusal is not None:
                return "delegation_replayed"
        return None
