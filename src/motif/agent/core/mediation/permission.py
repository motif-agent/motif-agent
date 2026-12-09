from collections.abc import Mapping
from collections.abc import Set as AbstractSet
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
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.policy.layers import EffectivePolicy

SHARED_TENANT = "*shared*"


class PrincipalDirectory(Protocol):
    def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]: ...


Grants = Mapping[PrincipalRef, frozenset[Permission]]


class StaticDirectory:
    def __init__(
        self,
        grants: Grants | None = None,
        *,
        tenants: Mapping[str, Grants] | None = None,
    ) -> None:
        if tenants is not None and grants is not None:
            raise ValueError(
                "core/mediation/permission.py: StaticDirectory: pass grants (single tenant) or "
                "tenants (multi-tenant), not both; put shared grants under "
                f"tenants['{SHARED_TENANT}']"
            )
        for tenant_id in tenants or {}:
            if not isinstance(tenant_id, str) or not tenant_id:
                raise ValueError(
                    "core/mediation/permission.py: StaticDirectory: tenant ids must be "
                    "non-empty strings"
                )
        self._grants = dict(grants or {})
        self._tenants = (
            None
            if tenants is None
            else {tenant_id: dict(scoped) for tenant_id, scoped in tenants.items()}
        )

    @property
    def tenant_scoped(self) -> bool:
        return self._tenants is not None

    def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]:
        if self._tenants is not None:
            return frozenset()
        return self._grants.get(principal, frozenset())

    def permissions_for(self, principal: PrincipalRef, tenant_id: str) -> frozenset[Permission]:
        if self._tenants is None:
            return self.permissions_of(principal)
        if not tenant_id or tenant_id == SHARED_TENANT:
            return frozenset()
        own = self._tenants.get(tenant_id, {}).get(principal, frozenset())
        shared = self._tenants.get(SHARED_TENANT, {}).get(principal, frozenset())
        return own | shared


def permissions_in_tenant(
    directory: PrincipalDirectory, principal: PrincipalRef, tenant_id: str
) -> frozenset[Permission]:
    scoped = getattr(directory, "permissions_for", None)
    held: object = (
        scoped(principal, tenant_id) if callable(scoped) else directory.permissions_of(principal)
    )
    if not isinstance(held, AbstractSet):
        _discard(held)
        raise TypeError(
            "core/mediation/permission.py: directory: lookups must be synchronous and return "
            "a set of permissions"
        )
    return frozenset(held)


def _discard(pending: object) -> None:
    close = getattr(pending, "close", None)
    if callable(close):
        close()


def isolates_tenants(directory: PrincipalDirectory) -> bool:
    if not callable(getattr(directory, "permissions_for", None)):
        return False
    return getattr(directory, "tenant_scoped", True) is True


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
        """The first reason the operation is refused, checked in a fixed order, or None."""
        permission = Permission(operation.resource, operation.action)
        if not self._policy.permits(permission):
            return RefusalReason.POLICY_DENIED
        principal = operation.principal
        refused = self._delegation_refusal(principal, operation.run_id)
        if refused is not None:
            return refused
        held = self._held(principal)
        if operation.mode is ExecutionMode.DELEGATED:
            tenant_id = principal.tenant_id
            held = held & permissions_in_tenant(self._directory, principal.requester, tenant_id)
            return None if permission in held else RefusalReason.PERMISSION_DENIED
        refused = self._purpose_refusal(operation.purpose_id, principal, permission)
        if refused is not None:
            return refused
        return None if permission in held else RefusalReason.PERMISSION_DENIED

    def _delegation_refusal(self, principal: PrincipalContext, run_id: str) -> str | None:
        violation = delegation_violation(principal, self._allowed_delegations)
        if violation is not None:
            return violation
        if self._delegation_proofs is not None:
            return self._delegation_proofs.violation(principal, run_id)
        if principal.delegation_chain and self._allowed_delegations is None:
            return RefusalReason.DELEGATION_UNVERIFIED
        return None

    def _held(self, principal: PrincipalContext) -> frozenset[Permission]:
        tenant_id = principal.tenant_id
        held = permissions_in_tenant(self._directory, principal.service, tenant_id)
        for agent in principal.agents:
            held = held & permissions_in_tenant(self._directory, agent, tenant_id)
        if self._delegation_proofs is not None:
            delegated_scope = self._delegation_proofs.scope_of(principal)
            if delegated_scope is not None:
                held = held & delegated_scope
        return held

    def _purpose_refusal(
        self, purpose_id: str | None, principal: PrincipalContext, permission: Permission
    ) -> str | None:
        purpose = self._purposes.get(purpose_id or "")
        if purpose is None:
            return RefusalReason.UNKNOWN_PURPOSE
        if purpose.service != principal.service:
            return RefusalReason.PURPOSE_NOT_BOUND_TO_SERVICE
        if purpose.tenant_id is not None and purpose.tenant_id != principal.tenant_id:
            return RefusalReason.CROSS_TENANT
        if permission not in purpose.permissions:
            return RefusalReason.PURPOSE_DOES_NOT_COVER_OPERATION
        return None
