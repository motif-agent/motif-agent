from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.kernel.digest import strict_json
from tystio.agent.kernel.receipts import Diagnostic, VerificationMethod

MODULE = "kernel/release.py"
_ALL_METHODS = frozenset(VerificationMethod)


UNSEALED_REASON = "receipt_set_unsealed"


UNAUTHENTICATED_REASON_PREFIX = "receipt_set_unauthenticated:"


class ReleaseDecision(StrEnum):
    RELEASE = "release"
    ABSTAIN = "abstain"
    BLOCK = "block"
    REVISE = "revise"
    HUMAN_REVIEW = "human_review"


class ReasonKind(StrEnum):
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


_SHORTFALL_KINDS = frozenset(
    {
        ReasonKind.FAILED,
        ReasonKind.UNKNOWN,
        ReasonKind.MISSING_RECEIPT,
        ReasonKind.INSUFFICIENT_ASSURANCE,
        ReasonKind.HUMAN_REVIEW,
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
        require_nonempty_text(MODULE, "requirement: dimension", self.dimension)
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


__all__ = [
    "AllOf",
    "AnyOf",
    "DEFAULT_STATUS_MAP",
    "ReasonKind",
    "ReleaseDecision",
    "ReleasePolicy",
    "ReleaseResult",
    "Requirement",
    "RequirementNode",
    "UNAUTHENTICATED_REASON_PREFIX",
    "dimensions_of",
    "is_shortfall_reason",
]
