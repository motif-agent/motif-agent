from collections.abc import Sequence
from dataclasses import dataclass

from tystio.agent._internal.runtime.policy.holder import PolicyHolder
from tystio.agent.kernel.dimensions import AssuranceRegistry, RegistryError
from tystio.agent.kernel.operation import Operation, OperationKind, Route, Rule
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.kernel.policy.bundle import PolicyBundle
from tystio.agent.kernel.policy.layers import EffectivePolicy, PolicyLayer, combine
from tystio.agent.kernel.reasons import RefusalReason
from tystio.agent.kernel.receipts import Diagnostic
from tystio.agent.kernel.release import ReleasePolicy, dimensions_of
from tystio.agent.sdk.security.config import SecurityConfig, fail

MODULE = "sdk/security/release_basis.py"

RELEASE_ROUTE: Route = (OperationKind.RELEASE, "release", "release")

UNAVAILABLE_DIMENSION = "security.release_policy_unavailable"

RELEASE_POLICY_INVALID = "release_policy_invalid"

UNKNOWN_DIMENSION = "unknown_dimension"


@dataclass(frozen=True)
class ReleaseBasis:
    policy: ReleasePolicy | None
    denial: str | None
    diagnostics: tuple[Diagnostic, ...] = ()


class FailClosedRule:
    def __init__(self, name: str, rule: Rule) -> None:
        self._name = name
        self._rule = rule

    def __call__(self, operation: Operation) -> str | None:
        try:
            return self._rule(operation)
        except Exception:  # noqa: BLE001 -- a rule that raises denies the operation as unavailable
            return f"{self._name}_unavailable"


def release_basis_of(effective: EffectivePolicy, registry: AssuranceRegistry) -> ReleaseBasis:
    try:
        return ReleaseBasis(effective.release_policy(registry), None)
    except RegistryError:
        referenced = effective.required_dimensions.union(
            effective.revisable_dimensions,
            effective.human_review_dimensions,
            *(dimensions_of(node) for node in effective.requirements),
        )
        unknown = sorted(referenced - registry.known_dimensions())
        found = tuple(Diagnostic(UNKNOWN_DIMENSION, dimension) for dimension in unknown)
        return ReleaseBasis(None, RELEASE_POLICY_INVALID, found)


def _invalid_detail(basis: ReleaseBasis) -> str:
    unknown = [d.target for d in basis.diagnostics if d.code == UNKNOWN_DIMENSION]
    return f"unregistered dimensions {unknown}" if unknown else "invalid release policy"


class HolderRelease:
    def __init__(self, holder: PolicyHolder, registry: AssuranceRegistry) -> None:
        self.holder = holder
        self._registry = registry

    def problem(self, bundle: PolicyBundle) -> str | None:
        basis = release_basis_of(bundle.effective_policy(), self._registry)
        return None if basis.denial is None else _invalid_detail(basis)

    def basis(self) -> ReleaseBasis:
        return self.state()[1]

    def state(self) -> tuple[str | None, ReleaseBasis]:
        # Why: one view, so the denial, the policy and the version label describe the same bundle.
        view = self.holder.view()
        denial = view.denial_reason(RELEASE_ROUTE)
        if denial is not None:
            return view.label, ReleaseBasis(None, denial)
        effective = view.effective_policy()
        if effective is None:
            return view.label, ReleaseBasis(None, RefusalReason.NO_POLICY_BUNDLE)
        return view.label, release_basis_of(effective, self._registry)


class StaticRelease:
    def __init__(self, effective: EffectivePolicy, registry: AssuranceRegistry) -> None:
        self._effective = effective
        self._basis = release_basis_of(effective, registry)

    def basis(self) -> ReleaseBasis:
        return self._basis

    def state(self) -> tuple[str | None, ReleaseBasis]:
        return None, self._basis

    def permission_denial(self, permission: Permission) -> str | None:
        return None if self._effective.permits(permission) else RefusalReason.POLICY_DENIED


def release_source(
    config: SecurityConfig,
    registry: AssuranceRegistry,
    policy_layers: Sequence[PolicyLayer] | None,
) -> HolderRelease | StaticRelease:
    holder = config.policy_holder
    if holder is None:
        if policy_layers is None:
            fail(MODULE, "policy_layers", "are required without a policy_holder")
        static = StaticRelease(combine(list(policy_layers)), registry)
        if static.basis().denial == RELEASE_POLICY_INVALID:
            fail(MODULE, "policy_layers", f"the layers reference {_invalid_detail(static.basis())}")
        return static
    release = HolderRelease(holder, registry)
    current = release.basis()
    if current.denial == RELEASE_POLICY_INVALID:
        fail(MODULE, "policy_holder", f"the current bundle references {_invalid_detail(current)}")
    return release


def unavailable_release_policy() -> ReleasePolicy:
    return ReleasePolicy(required_dimensions=frozenset({UNAVAILABLE_DIMENSION}))


__all__ = [
    "ReleaseBasis",
]
