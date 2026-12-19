from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.kernel.digest import canonical_bytes

MODULE = "kernel/labels.py"


class ClassificationLevel(IntEnum):
    PUBLIC = 0
    INTERNAL = 1
    CONFIDENTIAL = 2
    RESTRICTED = 3


class LabelError(Exception): ...


@dataclass(frozen=True)
class SecurityLabel:
    classification: ClassificationLevel = ClassificationLevel.PUBLIC
    compartments: frozenset[str] = frozenset()

    def join(self, other: "SecurityLabel") -> "SecurityLabel":
        return SecurityLabel(
            ClassificationLevel(max(self.classification, other.classification)),
            self.compartments | other.compartments,
        )

    def dominates(self, other: "SecurityLabel") -> bool:
        return (
            self.classification >= other.classification and self.compartments >= other.compartments
        )


@dataclass(frozen=True)
class Destination:
    destination_id: str
    clearance: SecurityLabel

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "destination_id", self.destination_id)


@dataclass(frozen=True)
class Declassifier:
    declassifier_id: str
    max_input: SecurityLabel
    output: SecurityLabel
    transform: Callable[[Any], Any] | None = None

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "declassifier_id", self.declassifier_id)


@dataclass(frozen=True)
class SignedLabel:
    run_id: str
    snapshot_digest: str
    label: SecurityLabel
    issuer_id: str
    tag: str


@dataclass(frozen=True)
class DeclassificationGrant:
    run_id: str
    snapshot_digest: str
    declassifier_id: str
    input_label: SecurityLabel
    output_label: SecurityLabel
    issuer_id: str
    tag: str


LABEL_DOMAIN = b"label:"


DECLASSIFICATION_DOMAIN = b"declassification:"


def _label_fields(label: SecurityLabel) -> dict[str, object]:
    return {
        "classification": int(label.classification),
        "compartments": sorted(label.compartments),
    }


def label_payload(signed: SignedLabel) -> bytes:
    return LABEL_DOMAIN + canonical_bytes(
        {
            "run_id": signed.run_id,
            "snapshot_digest": signed.snapshot_digest,
            "label": _label_fields(signed.label),
            "issuer_id": signed.issuer_id,
        },
    )


def declassification_payload(grant: DeclassificationGrant) -> bytes:
    return DECLASSIFICATION_DOMAIN + canonical_bytes(
        {
            "run_id": grant.run_id,
            "snapshot_digest": grant.snapshot_digest,
            "declassifier_id": grant.declassifier_id,
            "input_label": _label_fields(grant.input_label),
            "output_label": _label_fields(grant.output_label),
            "issuer_id": grant.issuer_id,
        },
    )


__all__ = [
    "ClassificationLevel",
    "DeclassificationGrant",
    "Declassifier",
    "Destination",
    "LabelError",
    "SecurityLabel",
    "SignedLabel",
    "declassification_payload",
    "label_payload",
]
