from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, assert_never

from motif.agent.core.assurance.receipt import VerificationMethod
from motif.agent.core.assurance.release import AllOf, AnyOf, Requirement, RequirementNode
from motif.agent.core.checks import is_count, require_flag, require_text
from motif.agent.core.digest import canonical_bytes, canonical_json, strict_json
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.mediation.permission_value import Permission, permissions_to_json
from motif.agent.core.policy.bundle import (
    BundleRejected,
    BundleRejection,
    PolicyBundle,
    RelaxationApproval,
    RiskTier,
    RouteRisk,
)
from motif.agent.core.policy.layers import PolicyLayer

MODULE = "core/policy/codec.py"

BUNDLE_KIND = "policy_bundle"
RELAXATION_KIND = "relaxation_approval"
MAX_REQUIREMENT_DEPTH = 8
MICROSECOND = timedelta(microseconds=1)


def _requirement_to_json(node: RequirementNode) -> dict[str, Any]:
    if isinstance(node, Requirement):
        max_age = None if node.max_age is None else node.max_age // MICROSECOND
        return {
            "kind": "requirement",
            "dimension": node.dimension,
            "methods": sorted(method.value for method in node.methods),
            "require_independent": node.require_independent,
            "max_age_microseconds": max_age,
        }
    kind = "all_of" if isinstance(node, AllOf) else "any_of"
    return {"kind": kind, "items": [_requirement_to_json(item) for item in node.items]}


def _requirements_to_json(nodes: frozenset[RequirementNode]) -> list[dict[str, Any]]:
    encoded = [_requirement_to_json(node) for node in nodes]
    return sorted(encoded, key=canonical_json)


def layer_to_json(layer: PolicyLayer) -> dict[str, Any]:
    allowed = layer.allowed_permissions
    revisable = layer.revisable_dimensions
    return {
        "name": layer.name,
        "required_dimensions": sorted(layer.required_dimensions),
        "allowed_permissions": None if allowed is None else permissions_to_json(allowed),
        "forbidden_permissions": permissions_to_json(layer.forbidden_permissions),
        "requirements": _requirements_to_json(layer.requirements),
        "revisable_dimensions": None if revisable is None else sorted(revisable),
        "human_review_dimensions": sorted(layer.human_review_dimensions),
    }


def _items(value: object) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{MODULE}: items: expected a list")
    return value


def _permission_from_json(value: object) -> Permission:
    pair = _items(value)
    if len(pair) != 2:
        raise ValueError(f"{MODULE}: permission_from_json: expected a resource and an action")
    return Permission(
        require_text(MODULE, "resource", pair[0]),
        require_text(MODULE, "action", pair[1]),
    )


def _max_age_from_json(value: object) -> timedelta | None:
    if value is None:
        return None
    if not is_count(value):
        raise ValueError(f"{MODULE}: requirement: max_age must be an integer or null")
    return value * MICROSECOND


class RequirementKind(StrEnum):
    REQUIREMENT = "requirement"
    ALL_OF = "all_of"
    ANY_OF = "any_of"


def _requirement_from_json(value: object, *, depth: int = 0) -> RequirementNode:
    if depth > MAX_REQUIREMENT_DEPTH or not isinstance(value, dict):
        raise ValueError(f"{MODULE}: requirement: malformed or too deeply nested")
    try:
        kind = RequirementKind(value["kind"])
    except ValueError:
        raise ValueError(f"{MODULE}: requirement: unknown node kind") from None
    if kind is RequirementKind.REQUIREMENT:
        return Requirement(
            require_text(MODULE, "dimension", value["dimension"]),
            frozenset(
                VerificationMethod(require_text(MODULE, "methods", item))
                for item in _items(value["methods"])
            ),
            require_flag(MODULE, "require_independent", value["require_independent"]),
            _max_age_from_json(value["max_age_microseconds"]),
        )
    items = tuple(_requirement_from_json(item, depth=depth + 1) for item in _items(value["items"]))
    if kind is RequirementKind.ALL_OF:
        return AllOf(items)
    if kind is RequirementKind.ANY_OF:
        return AnyOf(items)
    assert_never(kind)


def layer_from_json(value: Mapping[str, Any]) -> PolicyLayer:
    allowed = value["allowed_permissions"]
    revisable = value["revisable_dimensions"]
    return PolicyLayer(
        name=require_text(MODULE, "name", value["name"]),
        required_dimensions=frozenset(
            require_text(MODULE, "required_dimensions", item)
            for item in _items(value["required_dimensions"])
        ),
        allowed_permissions=(
            None
            if allowed is None
            else frozenset(_permission_from_json(item) for item in _items(allowed))
        ),
        forbidden_permissions=frozenset(
            _permission_from_json(item) for item in _items(value["forbidden_permissions"])
        ),
        requirements=frozenset(
            _requirement_from_json(item) for item in _items(value["requirements"])
        ),
        revisable_dimensions=(
            None
            if revisable is None
            else frozenset(
                require_text(MODULE, "revisable_dimensions", item) for item in _items(revisable)
            )
        ),
        human_review_dimensions=frozenset(
            require_text(MODULE, "human_review_dimensions", item)
            for item in _items(value["human_review_dimensions"])
        ),
    )


def _route_risk_to_json(entry: RouteRisk) -> dict[str, str]:
    kind, resource, action = entry.route
    return {"kind": kind.value, "resource": resource, "action": action, "tier": entry.tier.value}


def _route_risk_from_json(value: Mapping[str, Any]) -> RouteRisk:
    route = (
        OperationKind(value["kind"]),
        require_text(MODULE, "resource", value["resource"]),
        require_text(MODULE, "action", value["action"]),
    )
    return RouteRisk(route, RiskTier(value["tier"]))


def _unsigned_fields(bundle: PolicyBundle) -> dict[str, Any]:
    return {
        "kind": BUNDLE_KIND,
        "bundle_id": bundle.bundle_id,
        "version": bundle.version,
        "issued_at": bundle.issued_at.isoformat(),
        "soft_expires_at": bundle.soft_expires_at.isoformat(),
        "hard_expires_at": bundle.hard_expires_at.isoformat(),
        "layers": [layer_to_json(layer) for layer in bundle.layers],
        "route_risks": [_route_risk_to_json(entry) for entry in bundle.route_risks],
        "default_risk": bundle.default_risk.value,
    }


def signed_bytes(bundle: PolicyBundle) -> bytes:
    return canonical_bytes(_unsigned_fields(bundle))


def encode_bundle(bundle: PolicyBundle) -> bytes:
    return canonical_bytes({**_unsigned_fields(bundle), "tag": bundle.tag})


def decode_bundle(raw: bytes) -> PolicyBundle:
    try:
        fields = strict_json(raw)
        if not isinstance(fields, dict) or fields.get("kind") != BUNDLE_KIND:
            raise ValueError(f"{MODULE}: decode_bundle: not a policy bundle")
        version = fields["version"]
        if not is_count(version):
            raise ValueError(f"{MODULE}: decode_bundle: version must be an integer")
        return PolicyBundle(
            bundle_id=require_text(MODULE, "bundle_id", fields["bundle_id"]),
            version=version,
            issued_at=datetime.fromisoformat(
                require_text(MODULE, "issued_at", fields["issued_at"])
            ),
            soft_expires_at=datetime.fromisoformat(
                require_text(MODULE, "soft_expires_at", fields["soft_expires_at"])
            ),
            hard_expires_at=datetime.fromisoformat(
                require_text(MODULE, "hard_expires_at", fields["hard_expires_at"])
            ),
            layers=tuple(layer_from_json(item) for item in _items(fields["layers"])),
            route_risks=tuple(
                _route_risk_from_json(item) for item in _items(fields["route_risks"])
            ),
            default_risk=RiskTier(fields["default_risk"]),
            tag=require_text(MODULE, "tag", fields["tag"]),
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as error:
        raise BundleRejected(BundleRejection.MALFORMED) from error


def relaxation_payload(approval: RelaxationApproval) -> bytes:
    return canonical_bytes(
        {
            "kind": RELAXATION_KIND,
            "bundle_id": approval.bundle_id,
            "from_version": approval.from_version,
            "to_version": approval.to_version,
            "bundle_digest": approval.bundle_digest,
        }
    )


__all__ = [
    "decode_bundle",
    "encode_bundle",
    "layer_from_json",
    "layer_to_json",
    "relaxation_payload",
    "signed_bytes",
]
