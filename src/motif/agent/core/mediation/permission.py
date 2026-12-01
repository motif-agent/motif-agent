from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from motif.agent.core.mediation.kernel import ExecutionMode, Operation
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import (
    AllowedDelegations,
    DelegationProofVerifier,
    PrincipalContext,
    PrincipalRef,
    delegation_violation,
)
from motif.agent.core.policy.layers import EffectivePolicy

SHARED_TENANT = "*shared*"
POLICY_DENIED = "policy_denied"


class PrincipalDirectory(Protocol):
    def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]: ...


class StaticDirectory:
    def __init__(self, grants: Mapping[PrincipalRef, frozenset[Permission]]) -> None:
        self._grants = dict(grants)

    def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]:
        return self._grants.get(principal, frozenset())


@dataclass(frozen=True)
class ServicePurpose:
    purpose_id: str
    service: PrincipalRef
    permissions: frozenset[Permission]
    tenant_id: str | None = None


class PermissionRule:
    def __init__(
        self,
        directory: PrincipalDirectory,
        purposes: Mapping[str, ServicePurpose],
        policy: EffectivePolicy,
        allowed_delegations: AllowedDelegations | None = None,
        delegation_proofs: DelegationProofVerifier | None = None,
    ) -> None:
        self._directory = directory
        self._purposes = dict(purposes)
        self._policy = policy
        self._allowed_delegations = allowed_delegations
        self._delegation_proofs = delegation_proofs

    def __call__(self, operation: Operation) -> str | None:
        permission = Permission(operation.resource, operation.action)
        if not self._policy.permits(permission):
            return POLICY_DENIED
        principal = operation.principal
        violation = delegation_violation(principal, self._allowed_delegations)
        if violation is not None:
            return violation
        if self._delegation_proofs is not None:
            proof_violation = self._delegation_proofs.violation(principal, operation.run_id)
            if proof_violation is not None:
                return proof_violation
        elif principal.delegation_chain and self._allowed_delegations is None:
            return "delegation_unverified"
        held = self._directory.permissions_of(principal.service)
        for agent in principal.agents:
            held = held & self._directory.permissions_of(agent)
        if self._delegation_proofs is not None:
            delegated_scope = self._delegation_proofs.scope_of(principal)
            if delegated_scope is not None:
                held = held & delegated_scope
        if operation.mode is ExecutionMode.DELEGATED:
            held = held & self._directory.permissions_of(principal.requester)
            return None if permission in held else "permission_denied"
        purpose = self._purposes.get(operation.purpose_id or "")
        if purpose is None:
            return "unknown_purpose"
        if purpose.service != principal.service:
            return "purpose_not_bound_to_service"
        if purpose.tenant_id is not None and purpose.tenant_id != principal.tenant_id:
            return "cross_tenant"
        if permission not in purpose.permissions:
            return "purpose_does_not_cover_operation"
        return None if permission in held else "permission_denied"


class DelegationRule:
    def __init__(
        self,
        allowed: AllowedDelegations,
        delegation_proofs: DelegationProofVerifier | None = None,
    ) -> None:
        self._allowed = allowed
        self._delegation_proofs = delegation_proofs

    def __call__(self, operation: Operation) -> str | None:
        violation = delegation_violation(operation.principal, self._allowed)
        if violation is not None or self._delegation_proofs is None:
            return violation
        return self._delegation_proofs.violation(operation.principal, operation.run_id)


TenantOf = Mapping[str, str] | Callable[[str], str | None]


class TenantBoundary:
    def __init__(self, tenant_of: TenantOf) -> None:
        self._tenant_of = tenant_of

    def __call__(self, operation: Operation) -> str | None:
        principal: PrincipalContext = operation.principal
        if not principal.tenant_id or principal.tenant_id == SHARED_TENANT:
            return "tenant_unspecified"
        owner = self._owner_of(operation.resource)
        if not owner:
            return "tenant_unspecified"
        if owner == SHARED_TENANT or owner == principal.tenant_id:
            return None
        return "cross_tenant"

    def _owner_of(self, resource: str) -> str | None:
        if callable(self._tenant_of):
            return self._tenant_of(resource)
        return self._tenant_of.get(resource)
