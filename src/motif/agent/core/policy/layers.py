from collections.abc import Sequence
from dataclasses import dataclass

from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.assurance.release import ReleasePolicy, RequirementNode, dimensions_of
from motif.agent.core.checks import require_nonempty_text
from motif.agent.core.mediation.permission_value import Permission

MODULE = "core/policy/layers.py"


@dataclass(frozen=True)
class PolicyLayer:
    name: str
    required_dimensions: frozenset[str] = frozenset()
    allowed_permissions: frozenset[Permission] | None = None
    forbidden_permissions: frozenset[Permission] = frozenset()
    requirements: frozenset[RequirementNode] = frozenset()
    revisable_dimensions: frozenset[str] | None = None
    human_review_dimensions: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "name", self.name)


@dataclass(frozen=True)
class EffectivePolicy:
    required_dimensions: frozenset[str]
    allowed_permissions: frozenset[Permission] | None
    forbidden_permissions: frozenset[Permission]
    requirements: frozenset[RequirementNode] = frozenset()
    revisable_dimensions: frozenset[str] = frozenset()
    human_review_dimensions: frozenset[str] = frozenset()

    def permits(self, permission: Permission) -> bool:
        if permission in self.forbidden_permissions:
            return False
        return self.allowed_permissions is None or permission in self.allowed_permissions

    def release_policy(self, registry: AssuranceRegistry) -> ReleasePolicy:
        referenced = self.required_dimensions.union(*(dimensions_of(r) for r in self.requirements))
        registry.require_known(
            referenced | self.revisable_dimensions | self.human_review_dimensions
        )
        accepted = frozenset(
            dimension for dimension in referenced if registry.allows_not_applicable(dimension)
        )
        return ReleasePolicy(
            self.required_dimensions,
            accepted,
            self.requirements,
            self.revisable_dimensions,
            self.human_review_dimensions,
        )


def combine(layers: Sequence[PolicyLayer]) -> EffectivePolicy:
    required = frozenset[str]().union(*(layer.required_dimensions for layer in layers))
    forbidden = frozenset[Permission]().union(*(layer.forbidden_permissions for layer in layers))
    restricting = [
        layer.allowed_permissions for layer in layers if layer.allowed_permissions is not None
    ]
    allowed = frozenset[Permission].intersection(*restricting) if restricting else None
    requirements = frozenset[RequirementNode]().union(*(layer.requirements for layer in layers))
    human_review = frozenset[str]().union(*(layer.human_review_dimensions for layer in layers))
    declared_revisable = [
        layer.revisable_dimensions for layer in layers if layer.revisable_dimensions is not None
    ]
    revisable = (
        frozenset[str].intersection(*declared_revisable) if declared_revisable else frozenset()
    )
    return EffectivePolicy(required, allowed, forbidden, requirements, revisable, human_review)


__all__ = ["EffectivePolicy", "PolicyLayer", "combine"]
