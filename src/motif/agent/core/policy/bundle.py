import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from functools import partial
from typing import Any, Protocol, runtime_checkable

from motif.agent.core.assurance.receipt import VerificationMethod
from motif.agent.core.assurance.release import AllOf, AnyOf, Requirement, RequirementNode
from motif.agent.core.checks import is_count, require_flag, require_text
from motif.agent.core.digest import canonical_bytes, canonical_json, digest_of_bytes, strict_json
from motif.agent.core.mediation.kernel import ExecutionGuard, Operation, OperationKind, Route
from motif.agent.core.mediation.permission import PermissionRule, PrincipalDirectory, ServicePurpose
from motif.agent.core.mediation.permission_value import Permission, permissions_to_json
from motif.agent.core.mediation.principal import AllowedDelegations, DelegationProofVerifier
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.policy.genesis import (
    DurableStateHolder,
    DurableStateLog,
    StateLog,
    StateLogFailed,
    StateMode,
    StatePurpose,
    check_state_arguments,
)
from motif.agent.core.policy.layers import EffectivePolicy, PolicyLayer, combine
from motif.agent.core.runs.clock import Clock, wall_clock
from motif.agent.core.signing import SignatureVerifier, payload_signature_holds, signature_holds

MODULE = "core/policy/bundle.py"

BUNDLE_KIND = "policy_bundle"
RELAXATION_KIND = "relaxation_approval"
NO_BUNDLE_LABEL = "bundle:none"
MAX_REQUIREMENT_DEPTH = 8
MICROSECOND = timedelta(microseconds=1)
ACCEPT_RECORD = "accept"
REVOKE_RECORD = "revoke"


class RiskTier(StrEnum):
    LOW = "low"
    HIGH = "high"


class BundlePhase(StrEnum):
    NONE = "none"
    FRESH = "fresh"
    DEGRADED = "degraded"
    EXPIRED = "expired"
    REVOKED = "revoked"


IN_FORCE_PHASES = frozenset({BundlePhase.FRESH, BundlePhase.DEGRADED})


class BundleRejection(StrEnum):
    MALFORMED = "malformed"
    FORGED = "forged"
    EXPIRED = "expired"
    REVOKED = "revoked"
    WRONG_BUNDLE = "wrong_bundle"
    ROLLBACK = "rollback"
    RELAXATION_NOT_APPROVED = "relaxation_not_approved"
    STATE_UNAVAILABLE = "state_unavailable"
    INVALID_POLICY = "invalid_policy"
    """A validator bound to the holder (each runtime's registry check) refused the bundle."""


class BundleRejected(Exception):
    def __init__(self, reason: BundleRejection, detail: str = "") -> None:
        suffix = f": {detail}" if detail else ""
        super().__init__(f"{MODULE}: rejection: {reason.value}{suffix}")
        self.reason = reason
        self.detail = detail


class RevocationNotDurable(BundleRejected):
    def __init__(self) -> None:
        Exception.__init__(
            self,
            f"{MODULE}: revocation: is in force in this process only and is not durable",
        )
        self.reason = BundleRejection.STATE_UNAVAILABLE
        self.detail = ""


class PolicyStateInvalid(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"{MODULE}: state: {reason}")
        self.reason = reason


@dataclass(frozen=True)
class RouteRisk:
    route: Route
    tier: RiskTier


@dataclass(frozen=True)
class PolicyBundle:
    bundle_id: str
    version: int
    issued_at: datetime
    soft_expires_at: datetime
    hard_expires_at: datetime
    layers: tuple[PolicyLayer, ...]
    route_risks: tuple[RouteRisk, ...] = ()
    default_risk: RiskTier = RiskTier.HIGH
    tag: str = ""

    def risk_of(self, route: Route) -> RiskTier:
        for entry in self.route_risks:
            if entry.route == route:
                return entry.tier
        return self.default_risk

    def effective_policy(self) -> EffectivePolicy:
        return combine(self.layers)


@dataclass(frozen=True)
class RelaxationApproval:
    bundle_id: str
    from_version: int
    to_version: int
    bundle_digest: str
    tag: str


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


def _requirement_from_json(value: object, depth: int = 0) -> RequirementNode:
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
    items = tuple(_requirement_from_json(item, depth + 1) for item in _items(value["items"]))
    return AllOf(items) if kind is RequirementKind.ALL_OF else AnyOf(items)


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


def _is_well_formed(bundle: PolicyBundle) -> bool:
    instants = (bundle.issued_at, bundle.soft_expires_at, bundle.hard_expires_at)
    if any(instant.tzinfo is None for instant in instants):
        return False
    if isinstance(bundle.version, bool) or bundle.version < 1:
        return False
    if not bundle.issued_at <= bundle.soft_expires_at <= bundle.hard_expires_at:
        return False
    routes = [entry.route for entry in bundle.route_risks]
    return len(routes) == len(set(routes))


def _routes_of(*bundles: PolicyBundle) -> set[Route]:
    return {entry.route for bundle in bundles for entry in bundle.route_risks}


def relaxes(previous: PolicyBundle, successor: PolicyBundle) -> bool:
    before = previous.effective_policy()
    after = successor.effective_policy()
    if not after.required_dimensions >= before.required_dimensions:
        return True
    if not after.forbidden_permissions >= before.forbidden_permissions:
        return True
    if before.allowed_permissions is not None:
        if after.allowed_permissions is None:
            return True
        if not after.allowed_permissions <= before.allowed_permissions:
            return True
    if not after.requirements >= before.requirements:
        return True
    if not after.human_review_dimensions >= before.human_review_dimensions:
        return True
    if not after.revisable_dimensions <= before.revisable_dimensions:
        return True
    if previous.default_risk is RiskTier.HIGH and successor.default_risk is RiskTier.LOW:
        return True
    return any(
        previous.risk_of(route) is RiskTier.HIGH and successor.risk_of(route) is RiskTier.LOW
        for route in _routes_of(previous, successor)
    )


class PolicyVersionSink(Protocol):
    def set_policy_version(self, policy_version: str) -> None: ...


@runtime_checkable
class GuardedVersionSink(Protocol):
    """A sink that also runs the holder's execution guard; the kernel is one."""

    def add_execution_guard(self, guard: ExecutionGuard) -> None: ...


def register_execution_guard(sink: object, guard: ExecutionGuard) -> None:
    """Hand ``guard`` to a sink that declares ``add_execution_guard``; others only get versions."""
    if isinstance(sink, GuardedVersionSink):
        sink.add_execution_guard(guard)


def _label_of(bundle: PolicyBundle | None, revoked: bool) -> str:
    if bundle is None:
        return NO_BUNDLE_LABEL
    suffix = ":revoked" if revoked else ""
    return f"bundle:{bundle.bundle_id}@{bundle.version}{suffix}"


BundleValidator = Callable[[PolicyBundle], str | None]


def _require_recordable(bundle_id: object, version: object) -> None:
    """Refuse a revocation the state log could not hold, before it is in force anywhere."""
    if not is_count(version):
        raise ValueError(f"{MODULE}: revoke: version: must be an integer")
    try:
        require_text(MODULE, "revoke: bundle_id", bundle_id).encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(
            f"{MODULE}: revoke: bundle_id: is not valid UTF-8 (lone surrogate)"
        ) from None


class PolicyHolder(DurableStateHolder):
    def __init__(
        self,
        verifier: SignatureVerifier,
        clock: Clock | None = None,
        *,
        relaxation_verifier: SignatureVerifier | None = None,
        minimum_version: int = 0,
        state_log: StateLog | None = None,
        state_mode: StateMode | None = None,
        expected_log_id: str | None = None,
    ) -> None:
        check_state_arguments(MODULE, state_log, state_mode, expected_log_id)
        self._verifier = verifier
        self._relaxation_verifier = relaxation_verifier
        self._clock: Clock = clock if clock is not None else wall_clock
        self._highest_version = minimum_version - 1
        self._current: PolicyBundle | None = None
        self._revoked: set[tuple[str, int]] = set()
        self._pending_durable: set[tuple[str, int]] = set()
        self._sinks: list[PolicyVersionSink] = []
        self._validators: list[BundleValidator] = []
        self._lock = threading.Lock()
        self._minimum_version = minimum_version
        self._state: DurableStateLog | None = None
        if state_log is not None and state_mode is not None:
            self._state = DurableStateLog(
                state_log,
                StatePurpose.POLICY,
                state_mode,
                expected_log_id,
                invalid=PolicyStateInvalid,
                unavailable=partial(BundleRejected, BundleRejection.STATE_UNAVAILABLE),
                failed_earlier_message=f"{MODULE}: append: policy state log failed earlier",
            )
            self._restore(self._state.restored_records, minimum_version)

    @property
    def current(self) -> PolicyBundle | None:
        return self._current

    @property
    def minimum_version(self) -> int:
        return self._minimum_version

    @property
    def pending_revocations(self) -> frozenset[tuple[str, int]]:
        with self._lock:
            return frozenset(self._pending_durable)

    @property
    def policy_version(self) -> str:
        with self._lock:
            return self._label()

    def attach(self, sink: PolicyVersionSink) -> None:
        with self._lock:
            self._sinks.append(sink)
            sink.set_policy_version(self._label())
            register_execution_guard(sink, self.execution_guard)

    def add_validator(self, validator: BundleValidator) -> None:
        """Checks a current bundle still in force first; one the validator refuses is rejected."""
        with self._lock:
            if self._current is not None and self._phase() in IN_FORCE_PHASES:
                self._check_valid(self._current, validators=(validator,))
            self._validators.append(validator)

    def phase(self) -> BundlePhase:
        with self._lock:
            return self._phase()

    def effective_policy(self) -> EffectivePolicy | None:
        with self._lock:
            if self._current is None or self._phase() not in (
                BundlePhase.FRESH,
                BundlePhase.DEGRADED,
            ):
                return None
            return self._current.effective_policy()

    def denial_reason(self, route: Route) -> str | None:
        with self._lock:
            phase = self._phase()
            bundle = self._current
        if bundle is None:
            return RefusalReason.NO_POLICY_BUNDLE
        if phase is BundlePhase.REVOKED:
            return RefusalReason.BUNDLE_REVOKED
        if phase is BundlePhase.EXPIRED:
            return RefusalReason.BUNDLE_EXPIRED
        if phase is BundlePhase.DEGRADED and bundle.risk_of(route) is RiskTier.HIGH:
            return RefusalReason.BUNDLE_STALE_HIGH_RISK
        return None

    def execution_guard(self, operation: Operation) -> str | None:
        return self.denial_reason(operation.route)

    def revoke(self, bundle_id: str, version: int) -> None:
        key = (bundle_id, version)
        _require_recordable(bundle_id, version)
        with self._lock:
            if key in self._revoked and key not in self._pending_durable:
                return
            self._revoked.add(key)
            if self._state is not None:
                self._pending_durable.add(key)
            try:
                self._notify()
            finally:
                self._write_revocation(bundle_id, version)
                self._pending_durable.discard(key)

    def _write_revocation(self, bundle_id: str, version: int) -> None:
        if self._state is None:
            return
        record = {"type": REVOKE_RECORD, "bundle_id": bundle_id, "version": version}
        try:
            self._state.append(record, refuse_when_failed=False)
        except StateLogFailed as error:
            raise RevocationNotDurable() from error.__cause__

    def offer(self, bundle: PolicyBundle, approval: RelaxationApproval | None = None) -> None:
        with self._lock:
            if self._is_active(bundle):
                return
            self._check_acceptable(bundle)
            self._check_valid(bundle)
            previous = self._current
            if previous is not None and relaxes(previous, bundle):
                self._check_approval(previous, bundle, approval)
            self._append(
                {
                    "type": ACCEPT_RECORD,
                    "bundle_id": bundle.bundle_id,
                    "version": bundle.version,
                    "bundle": encode_bundle(bundle).decode("utf-8"),
                }
            )
            self._current = bundle
            self._highest_version = bundle.version
            self._notify()

    def _is_active(self, bundle: PolicyBundle) -> bool:
        current = self._current
        if current is None or self._phase() in (BundlePhase.REVOKED, BundlePhase.EXPIRED):
            return False
        try:
            return encode_bundle(current) == encode_bundle(bundle)
        except (AttributeError, TypeError, ValueError, RecursionError, OverflowError):
            return False

    def _restore(self, records: Sequence[Mapping[str, Any]], minimum_version: int) -> None:
        self._highest_version = 0
        last_accept = max(
            (i for i, record in enumerate(records) if record.get("type") == ACCEPT_RECORD),
            default=-1,
        )
        for index, record in enumerate(records):
            try:
                self._restore_record(record, verify_signature=index == last_accept)
            except (KeyError, TypeError, ValueError, OverflowError, BundleRejected) as error:
                raise PolicyStateInvalid(f"record {index} is not restorable") from error
        if self._current is not None and self._current.version < minimum_version:
            raise PolicyStateInvalid("restored bundle is older than the required minimum version")
        self._highest_version = max(self._highest_version, minimum_version - 1)

    def _restore_record(self, record: Mapping[str, Any], *, verify_signature: bool) -> None:
        kind = record["type"]
        bundle_id = require_text(MODULE, "bundle_id", record["bundle_id"])
        version = record["version"]
        if not is_count(version):
            raise ValueError(f"{MODULE}: version must be an integer")
        if kind == REVOKE_RECORD:
            self._revoked.add((bundle_id, version))
            return
        if kind != ACCEPT_RECORD:
            raise ValueError(f"{MODULE}: unknown record type")
        bundle = decode_bundle(require_text(MODULE, "bundle", record["bundle"]).encode("utf-8"))
        if (bundle.bundle_id, bundle.version) != (bundle_id, version):
            raise ValueError(f"{MODULE}: record does not describe its bundle")
        if verify_signature and not signature_holds(
            self._verifier, signed_bytes(bundle), bundle.tag
        ):
            raise ValueError(f"{MODULE}: restored bundle signature does not verify")
        if not _is_well_formed(bundle):
            raise ValueError(f"{MODULE}: restored bundle is malformed")
        if self._current is not None and self._current.bundle_id != bundle.bundle_id:
            raise ValueError(f"{MODULE}: restored bundles belong to different bundle ids")
        if bundle.version <= self._highest_version:
            raise ValueError(f"{MODULE}: restored versions are not increasing")
        self._current = bundle
        self._highest_version = bundle.version

    def _phase(self) -> BundlePhase:
        bundle = self._current
        if bundle is None:
            return BundlePhase.NONE
        if (bundle.bundle_id, bundle.version) in self._revoked:
            return BundlePhase.REVOKED
        now = self._clock()
        if now >= bundle.hard_expires_at:
            return BundlePhase.EXPIRED
        if now >= bundle.soft_expires_at:
            return BundlePhase.DEGRADED
        return BundlePhase.FRESH

    def _label(self) -> str:
        revoked = self._phase() is BundlePhase.REVOKED
        return _label_of(self._current, revoked)

    def _notify(self) -> None:
        label = self._label()
        for sink in self._sinks:
            sink.set_policy_version(label)

    def _check_acceptable(self, bundle: PolicyBundle) -> None:
        if not payload_signature_holds(self._verifier, lambda: signed_bytes(bundle), bundle.tag):
            raise BundleRejected(BundleRejection.FORGED)
        if not _is_well_formed(bundle):
            raise BundleRejected(BundleRejection.MALFORMED)
        if self._clock() >= bundle.hard_expires_at:
            raise BundleRejected(BundleRejection.EXPIRED)
        if (bundle.bundle_id, bundle.version) in self._revoked:
            raise BundleRejected(BundleRejection.REVOKED)
        if self._current is not None and self._current.bundle_id != bundle.bundle_id:
            raise BundleRejected(BundleRejection.WRONG_BUNDLE)
        if bundle.version <= self._highest_version:
            raise BundleRejected(BundleRejection.ROLLBACK)

    def _check_valid(
        self, bundle: PolicyBundle, *, validators: Sequence[BundleValidator] | None = None
    ) -> None:
        for validator in self._validators if validators is None else validators:
            try:
                problem = validator(bundle)
            except Exception as error:  # noqa: BLE001 -- a failing validator rejects the policy (fails closed)
                problem = f"validator failed: {type(error).__name__}"
            if problem is not None:
                raise BundleRejected(BundleRejection.INVALID_POLICY, problem)

    def _check_approval(
        self, previous: PolicyBundle, bundle: PolicyBundle, approval: RelaxationApproval | None
    ) -> None:
        verifier = self._relaxation_verifier
        if verifier is None or approval is None:
            raise BundleRejected(BundleRejection.RELAXATION_NOT_APPROVED)
        bound = (
            approval.bundle_id == bundle.bundle_id
            and approval.from_version == previous.version
            and approval.to_version == bundle.version
            and approval.bundle_digest == digest_of_bytes(signed_bytes(bundle))
        )
        signed = payload_signature_holds(
            verifier, lambda: relaxation_payload(approval), approval.tag
        )
        if not bound or not signed:
            raise BundleRejected(BundleRejection.RELAXATION_NOT_APPROVED)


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
            self._delegation_proofs,
        )
        return rule(operation)


__all__ = [
    "BundlePermissionRule",
    "BundlePhase",
    "BundleRejected",
    "BundleRejection",
    "BundleRule",
    "BundleValidator",
    "GuardedVersionSink",
    "PolicyBundle",
    "PolicyHolder",
    "PolicyStateInvalid",
    "PolicyVersionSink",
    "RelaxationApproval",
    "RevocationNotDurable",
    "RiskTier",
    "RouteRisk",
    "decode_bundle",
    "encode_bundle",
    "layer_from_json",
    "layer_to_json",
    "register_execution_guard",
    "relaxation_payload",
    "signed_bytes",
]
