from collections.abc import Callable, Mapping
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
from motif.agent.core.policy.layers import EffectivePolicy

SHARED_TENANT = "*shared*"
POLICY_DENIED = "policy_denied"


class PrincipalDirectory(Protocol):
    """Answers which permissions a principal holds.

    ``permissions_of(principal)`` is the required, tenant-blind lookup. A directory may also
    define ``permissions_for(principal, tenant_id)``; when it does, every permission check
    calls that method with the tenant of the authenticated ``PrincipalContext`` and never
    calls ``permissions_of``. A directory without ``permissions_for`` grants the same
    permissions to a user id in every tenant, so it fits a single-tenant deployment only;
    ``Runtime.security_report()`` says so in the ``permission_policy`` detail.
    """

    def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]: ...


Grants = Mapping[PrincipalRef, frozenset[Permission]]


class StaticDirectory:
    """A fixed, in-process ``PrincipalDirectory``.

    ``StaticDirectory(grants)`` is single-tenant: every grant applies whatever the caller's
    tenant is. ``StaticDirectory(tenants={tenant_id: grants, ...})`` is multi-tenant: a
    principal holds only the grants listed under its own tenant, plus the grants listed under
    ``SHARED_TENANT`` (meant for service and agent principals that serve every tenant). An
    unknown, empty or ``SHARED_TENANT`` caller tenant holds nothing, and so does the
    tenant-blind ``permissions_of``. The two forms cannot be mixed.
    """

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
        """True when grants were given per tenant through ``tenants=``."""
        return self._tenants is not None

    def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]:
        """Tenant-blind lookup: all grants when single-tenant, nothing when tenant-scoped."""
        if self._tenants is not None:
            return frozenset()
        return self._grants.get(principal, frozenset())

    def permissions_for(self, principal: PrincipalRef, tenant_id: str) -> frozenset[Permission]:
        """The grants ``principal`` holds when acting in ``tenant_id``.

        A single-tenant directory answers through ``permissions_of``, so a subclass that
        overrides ``permissions_of`` keeps working.
        """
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
    """The single tenant-aware permission lookup used by every permission check."""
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
    """Whether ``directory`` scopes grants by tenant, as reported by ``security_report()``."""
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
        tenant_id = principal.tenant_id
        held = permissions_in_tenant(self._directory, principal.service, tenant_id)
        for agent in principal.agents:
            held = held & permissions_in_tenant(self._directory, agent, tenant_id)
        if self._delegation_proofs is not None:
            delegated_scope = self._delegation_proofs.scope_of(principal)
            if delegated_scope is not None:
                held = held & delegated_scope
        if operation.mode is ExecutionMode.DELEGATED:
            held = held & permissions_in_tenant(self._directory, principal.requester, tenant_id)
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
