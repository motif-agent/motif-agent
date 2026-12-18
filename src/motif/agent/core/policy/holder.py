import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from typing import Any, Protocol, assert_never

from motif.agent.core.checks import declared_callable, is_count, require_nonempty_text, require_text
from motif.agent.core.digest import digest_of_bytes
from motif.agent.core.mediation.kernel import ExecutionGuard, Operation, Route
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.policy.bundle import (
    BundleRejected,
    BundleRejection,
    PolicyBundle,
    RelaxationApproval,
    RiskTier,
    is_well_formed,
    relaxes,
)
from motif.agent.core.policy.codec import (
    decode_bundle,
    encode_bundle,
    relaxation_payload,
    signed_bytes,
)
from motif.agent.core.policy.layers import EffectivePolicy
from motif.agent.core.runs.clock import Clock, wall_clock
from motif.agent.core.signing import SignatureVerifier, payload_signature_holds, signature_holds
from motif.agent.core.state_log import (
    DurableStateHolder,
    DurableStateLog,
    StateAppendFailed,
    StateLog,
    StateMode,
    StatePurpose,
    check_state_arguments,
)

MODULE = "core/policy/holder.py"

NO_BUNDLE_LABEL = "bundle:none"
ACCEPT_RECORD = "accept"
REVOKE_RECORD = "revoke"


class BundlePhase(StrEnum):
    NONE = "none"
    FRESH = "fresh"
    DEGRADED = "degraded"
    EXPIRED = "expired"
    REVOKED = "revoked"


IN_FORCE_PHASES = frozenset({BundlePhase.FRESH, BundlePhase.DEGRADED})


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


class PolicyVersionSink(Protocol):
    """Optional: add_execution_guard(guard) also runs the holder's guard; the kernel has it."""

    def set_policy_version(self, policy_version: str) -> None: ...


def register_execution_guard(sink: object, guard: ExecutionGuard) -> None:
    """Hand ``guard`` to a sink that declares ``add_execution_guard``; others only get versions."""
    register = declared_callable(MODULE, sink, "add_execution_guard")
    if register is not None:
        register(guard)


def _label_of(bundle: PolicyBundle | None, *, revoked: bool) -> str:
    if bundle is None:
        return NO_BUNDLE_LABEL
    suffix = ":revoked" if revoked else ""
    return f"bundle:{bundle.bundle_id}@{bundle.version}{suffix}"


BundleValidator = Callable[[PolicyBundle], str | None]


@dataclass(frozen=True)
class PolicyView:
    """The holder's bundle, phase and version label, read together under one lock."""

    label: str
    phase: BundlePhase
    bundle: PolicyBundle | None

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "label", self.label)

    def denial_reason(self, route: Route) -> str | None:
        bundle, phase = self.bundle, self.phase
        if bundle is None:
            return RefusalReason.NO_POLICY_BUNDLE
        if phase is BundlePhase.REVOKED:
            return RefusalReason.BUNDLE_REVOKED
        if phase is BundlePhase.EXPIRED:
            return RefusalReason.BUNDLE_EXPIRED
        if phase is BundlePhase.DEGRADED:
            if bundle.risk_of(route) is RiskTier.HIGH:
                return RefusalReason.BUNDLE_STALE_HIGH_RISK
            return None
        if phase is BundlePhase.FRESH or phase is BundlePhase.NONE:
            return None
        assert_never(phase)

    def effective_policy(self) -> EffectivePolicy | None:
        if self.bundle is None or self.phase not in IN_FORCE_PHASES:
            return None
        return self.bundle.effective_policy()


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

    def view(self) -> PolicyView:
        with self._lock:
            phase = self._phase()
            bundle = self._current
        return PolicyView(_label_of(bundle, revoked=phase is BundlePhase.REVOKED), phase, bundle)

    def effective_policy(self) -> EffectivePolicy | None:
        return self.view().effective_policy()

    def denial_reason(self, route: Route) -> str | None:
        return self.view().denial_reason(route)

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
        except StateAppendFailed as error:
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
        if current is None or self._phase() not in IN_FORCE_PHASES:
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
        if not is_well_formed(bundle):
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
        return _label_of(self._current, revoked=revoked)

    def _notify(self) -> None:
        label = self._label()
        for sink in self._sinks:
            sink.set_policy_version(label)

    def _check_acceptable(self, bundle: PolicyBundle) -> None:
        if not payload_signature_holds(self._verifier, lambda: signed_bytes(bundle), bundle.tag):
            raise BundleRejected(BundleRejection.FORGED)
        if not is_well_formed(bundle):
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


__all__ = [
    "BundlePhase",
    "BundleValidator",
    "PolicyHolder",
    "PolicyView",
    "PolicyStateInvalid",
    "PolicyVersionSink",
    "RevocationNotDurable",
    "register_execution_guard",
]
