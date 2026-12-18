from collections.abc import Mapping

from motif.agent._internal.runtime.policy.holder import PolicyHolder
from motif.agent.kernel.operation import Operation
from motif.agent.kernel.permission import PermissionRule, PrincipalDirectory, ServicePurpose
from motif.agent.kernel.principal import AllowedDelegations, DelegationProofVerifier
from motif.agent.kernel.reasons import RefusalReason


class BundleRule:
    def __init__(self, holder: PolicyHolder) -> None:
        self._holder = holder

    def __call__(self, operation: Operation) -> str | None:
        return self._holder.denial_reason(operation.route)


class BundlePermissionRule:
    def __init__(
        self,
        holder: PolicyHolder,
        directory: PrincipalDirectory,
        purposes: Mapping[str, ServicePurpose],
        allowed_delegations: AllowedDelegations | None = None,
        *,
        delegation_proofs: DelegationProofVerifier | None = None,
    ) -> None:
        self._holder = holder
        self._directory = directory
        self._purposes = dict(purposes)
        self._allowed_delegations = allowed_delegations
        self._delegation_proofs = delegation_proofs

    def __call__(self, operation: Operation) -> str | None:
        policy = self._holder.effective_policy()
        if policy is None:
            return RefusalReason.NO_POLICY_BUNDLE
        rule = PermissionRule(
            self._directory,
            self._purposes,
            policy,
            self._allowed_delegations,
            delegation_proofs=self._delegation_proofs,
        )
        return rule(operation)


__all__ = [
    "BundlePermissionRule",
    "BundleRule",
]
