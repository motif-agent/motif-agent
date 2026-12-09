import inspect
import secrets
import threading
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from motif.agent.core.checks import require_text
from motif.agent.core.digest import canonical_bytes, digest_of_bytes
from motif.agent.core.mediation.kernel import (
    Adapter,
    DeniedBeforeDispatch,
    MediationDenied,
    Operation,
    OperationKind,
    Route,
)
from motif.agent.core.mediation.principal import PrincipalRef, principal_to_json
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.policy.genesis import (
    DurableStateLog,
    StateLog,
    StateLogFailed,
    StateMode,
    StatePurpose,
    check_state_arguments,
)
from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import SignatureVerifier, payload_signature_holds


class RecordType(StrEnum):
    REQUEST = "request"
    DECISION = "decision"
    GRANT = "grant"
    CONSUME = "consume"


class Decision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ApprovalRequirement:
    allowed_approvers: frozenset[PrincipalRef]
    max_validity: timedelta


class ApprovalRequirements:
    def __init__(self, requirements: Mapping[Route, ApprovalRequirement]) -> None:
        for route, requirement in requirements.items():
            if not requirement.allowed_approvers:
                raise ValueError(
                    f"core/mediation/authorization.py: {route}: approvers must not be empty"
                )
            if requirement.max_validity <= timedelta(0):
                raise ValueError(
                    f"core/mediation/authorization.py: {route}: max_validity must be positive"
                )
        self._requirements = dict(requirements)

    def requirement_for(self, route: Route) -> ApprovalRequirement | None:
        return self._requirements.get(route)

    def requires(self, route: Route) -> bool:
        return route in self._requirements


@dataclass(frozen=True)
class ApprovalRequest:
    request_id: str
    requester: PrincipalRef
    tenant_id: str
    route: Route
    payload_digest: str
    policy_version: str
    allowed_approvers: frozenset[PrincipalRef]
    expires_at: datetime

    @property
    def digest(self) -> str:
        return digest_of_bytes(canonical_bytes(_request_fields(self)))


@dataclass(frozen=True)
class ApprovalGrant:
    request_id: str
    request_digest: str
    approver: PrincipalRef
    policy_version: str
    issued_at: datetime
    expires_at: datetime
    issuer_id: str
    tag: str


def _request_fields(request: ApprovalRequest) -> dict[str, Any]:
    return {
        "request_id": request.request_id,
        "requester": principal_to_json(request.requester),
        "tenant_id": request.tenant_id,
        "route": [str(part) for part in request.route],
        "payload_digest": request.payload_digest,
        "policy_version": request.policy_version,
        "allowed_approvers": sorted(principal_to_json(a) for a in request.allowed_approvers),
        "expires_at": request.expires_at.isoformat(),
    }


def _unsigned_grant_fields(grant: ApprovalGrant) -> dict[str, Any]:
    return {
        "request_id": grant.request_id,
        "request_digest": grant.request_digest,
        "approver": principal_to_json(grant.approver),
        "policy_version": grant.policy_version,
        "issued_at": grant.issued_at.isoformat(),
        "expires_at": grant.expires_at.isoformat(),
        "issuer_id": grant.issuer_id,
    }


def grant_payload(grant: ApprovalGrant) -> bytes:
    return canonical_bytes(_unsigned_grant_fields(grant))


class ApprovalStateInvalid(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"core/mediation/authorization.py: state: {reason}")
        self.reason = reason


MAX_CALLER_FIELD_BYTES = 256
DEFAULT_MAX_LIVE_REQUESTS = 10_000


def _principal_from_json(value: object) -> PrincipalRef:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(
            "core/mediation/authorization.py: principal_from_json: principal must be a kind and an "
            "id"
        )
    kind, identifier = value
    if not isinstance(kind, str) or not isinstance(identifier, str):
        raise ValueError(
            "core/mediation/authorization.py: principal_from_json: principal parts must be strings"
        )
    return PrincipalRef(kind, identifier)


def _caller_fields_fit(requester: PrincipalRef, payload_digest: str, tenant_id: str) -> bool:
    return all(
        len(field.encode("utf-8", "surrogatepass")) <= MAX_CALLER_FIELD_BYTES
        for field in (requester.kind, requester.id, payload_digest, tenant_id)
    )


def _request_record(request: ApprovalRequest) -> dict[str, Any]:
    return {"type": "request", **_request_fields(request)}


def _request_from_record(record: Mapping[str, Any]) -> ApprovalRequest:
    route = record["route"]
    if not isinstance(route, list) or len(route) != 3:
        raise ValueError(
            "core/mediation/authorization.py: request_from_record: route must have three parts"
        )
    approvers = record["allowed_approvers"]
    if not isinstance(approvers, list):
        raise ValueError(
            "core/mediation/authorization.py: request_from_record: approvers must be a list"
        )
    return ApprovalRequest(
        request_id=require_text("core/mediation/authorization.py", "text", record["request_id"]),
        requester=_principal_from_json(record["requester"]),
        tenant_id=require_text("core/mediation/authorization.py", "text", record["tenant_id"]),
        route=(
            OperationKind(require_text("core/mediation/authorization.py", "text", route[0])),
            require_text("core/mediation/authorization.py", "text", route[1]),
            require_text("core/mediation/authorization.py", "text", route[2]),
        ),
        payload_digest=require_text(
            "core/mediation/authorization.py", "text", record["payload_digest"]
        ),
        policy_version=require_text(
            "core/mediation/authorization.py", "text", record["policy_version"]
        ),
        allowed_approvers=frozenset(_principal_from_json(item) for item in approvers),
        expires_at=datetime.fromisoformat(
            require_text("core/mediation/authorization.py", "text", record["expires_at"])
        ),
    )


def _grant_fields(grant: ApprovalGrant) -> dict[str, Any]:
    return {**_unsigned_grant_fields(grant), "tag": grant.tag}


def _grant_from_fields(fields: object) -> ApprovalGrant:
    if not isinstance(fields, dict):
        raise ValueError(
            "core/mediation/authorization.py: grant_from_fields: grant must be an object"
        )
    return ApprovalGrant(
        request_id=require_text("core/mediation/authorization.py", "text", fields["request_id"]),
        request_digest=require_text(
            "core/mediation/authorization.py", "text", fields["request_digest"]
        ),
        approver=_principal_from_json(fields["approver"]),
        policy_version=require_text(
            "core/mediation/authorization.py", "text", fields["policy_version"]
        ),
        issued_at=datetime.fromisoformat(
            require_text("core/mediation/authorization.py", "text", fields["issued_at"])
        ),
        expires_at=datetime.fromisoformat(
            require_text("core/mediation/authorization.py", "text", fields["expires_at"])
        ),
        issuer_id=require_text("core/mediation/authorization.py", "text", fields["issuer_id"]),
        tag=require_text("core/mediation/authorization.py", "text", fields["tag"]),
    )


class ApprovalLedger:
    def __init__(
        self,
        *,
        verifier: SignatureVerifier,
        clock: Clock,
        policy_version: str,
        requirements: ApprovalRequirements,
        state_log: StateLog | None = None,
        state_mode: StateMode | None = None,
        expected_log_id: str | None = None,
        max_live_requests: int = DEFAULT_MAX_LIVE_REQUESTS,
    ) -> None:
        if max_live_requests <= 0:
            raise ValueError("core/mediation/authorization.py: max_live_requests: must be positive")
        check_state_arguments(
            "core/mediation/authorization.py", state_log, state_mode, expected_log_id
        )
        self._verifier = verifier
        self._clock = clock
        self._policy_version = policy_version
        self._requirements = requirements
        self._requests: dict[str, ApprovalRequest] = {}
        self._decisions: dict[str, Decision] = {}
        self._pending: dict[str, ApprovalGrant] = {}
        self._grants_by_target: dict[tuple[Route, str], list[ApprovalGrant]] = {}
        self._open_grants_by_target: dict[tuple[Route, str], dict[str, ApprovalGrant]] = {}
        self._consumed: set[str] = set()
        self._max_live_requests = max_live_requests
        self._lock = threading.Lock()
        self._state: DurableStateLog | None = None
        if state_log is not None and state_mode is not None:
            self._state = DurableStateLog(
                state_log,
                StatePurpose.APPROVALS,
                state_mode,
                expected_log_id,
                invalid=ApprovalStateInvalid,
                failed_earlier_message=(
                    "core/mediation/authorization.py: append: approval state log failed earlier"
                ),
            )
            self._restore(self._state.restored_records)

    @property
    def durable_state(self) -> bool:
        return self._state is not None

    @property
    def state_mode(self) -> StateMode | None:
        return None if self._state is None else self._state.mode

    @property
    def state_log_id(self) -> str | None:
        return None if self._state is None else self._state.log_id

    @property
    def state_anchored(self) -> bool:
        return self._state is not None and self._state.anchored

    @property
    def requirements(self) -> ApprovalRequirements:
        return self._requirements

    def set_policy_version(self, policy_version: str) -> None:
        with self._lock:
            self._policy_version = policy_version

    def decision_of(self, request_id: str) -> Decision | None:
        with self._lock:
            return self._decisions.get(request_id)

    def request(
        self, requester: PrincipalRef, route: Route, payload_digest: str, *, tenant_id: str
    ) -> ApprovalRequest:
        requirement = self._requirements.requirement_for(route)
        if requirement is None:
            raise ApprovalError("approval_not_required_for_route")
        if not _caller_fields_fit(requester, payload_digest, tenant_id):
            raise ApprovalError(RefusalReason.APPROVAL_FIELD_TOO_LONG)
        with self._lock:
            now = self._clock()
            request = ApprovalRequest(
                request_id=secrets.token_urlsafe(16),
                requester=requester,
                tenant_id=tenant_id,
                route=route,
                payload_digest=payload_digest,
                policy_version=self._policy_version,
                allowed_approvers=requirement.allowed_approvers,
                expires_at=now + requirement.max_validity,
            )
            self._require_capacity(request, now)
            self._append(_request_record(request))
            self._register_request(request)
        return request

    def _capacity_refusal(self, request: ApprovalRequest) -> str | None:
        if len(self._requests) >= self._max_live_requests:
            return RefusalReason.APPROVAL_CAPACITY_REQUESTS
        return None

    def _require_capacity(self, request: ApprovalRequest, now: datetime) -> None:
        if self._capacity_refusal(request) is None:
            return
        self._sweep_expired(now)
        refusal = self._capacity_refusal(request)
        if refusal is not None:
            raise ApprovalError(refusal)

    def _register_request(self, request: ApprovalRequest) -> None:
        self._requests[request.request_id] = request

    def _sweep_expired(self, now: datetime) -> None:
        expired = {
            request_id
            for request_id, request in self._requests.items()
            if now >= request.expires_at
        }
        targets = set()
        for request_id in expired:
            request = self._requests.pop(request_id)
            self._decisions.pop(request_id, None)
            self._pending.pop(request_id, None)
            self._consumed.discard(request_id)
            targets.add((request.route, request.payload_digest))
        for target in targets:
            kept = [
                g for g in self._grants_by_target.get(target, []) if g.request_id not in expired
            ]
            if kept:
                self._grants_by_target[target] = kept
            else:
                self._grants_by_target.pop(target, None)
            open_grants = self._open_grants_by_target.get(target, {})
            for request_id in expired:
                open_grants.pop(request_id, None)
            if not open_grants:
                self._open_grants_by_target.pop(target, None)

    def _require_decidable(
        self, request: ApprovalRequest, approver: PrincipalRef, now: datetime
    ) -> None:
        if self._requests.get(request.request_id) != request:
            raise ApprovalError("approval_request_unknown")
        if approver == request.requester:
            raise ApprovalError("approver_is_requester")
        if approver not in request.allowed_approvers:
            raise ApprovalError("approver_not_allowed")
        if request.request_id in self._decisions:
            raise ApprovalError("approval_already_decided")
        if now >= request.expires_at:
            raise ApprovalError("approval_request_expired")
        if request.policy_version != self._policy_version:
            raise ApprovalError("approval_policy_mismatch")

    def decide(
        self, request: ApprovalRequest, approver: PrincipalRef, decision: Decision
    ) -> ApprovalGrant | None:
        requirement = self._requirements.requirement_for(request.route)
        with self._lock:
            now = self._clock()
            if requirement is None:
                raise ApprovalError("approval_request_unknown")
            self._require_decidable(request, approver, now)
            template = ApprovalGrant(
                request_id=request.request_id,
                request_digest=request.digest,
                approver=approver,
                policy_version=self._policy_version,
                issued_at=now,
                expires_at=min(request.expires_at, now + requirement.max_validity),
                issuer_id="",
                tag="",
            )
            self._append(
                {
                    "type": "decision",
                    "request_id": request.request_id,
                    "decision": decision.value,
                    "template": (
                        _grant_fields(template) if decision is Decision.APPROVED else None
                    ),
                }
            )
            self._decisions[request.request_id] = decision
            if decision is Decision.REJECTED:
                return None
            self._pending[request.request_id] = template
        return template

    def accept_grant(self, grant: ApprovalGrant) -> None:
        with self._lock:
            template = self._pending.get(grant.request_id)
            if template is None:
                raise ApprovalError("approval_grant_unexpected")
            if replace(grant, issuer_id="", tag="") != template:
                raise ApprovalError("approval_grant_mismatch")
            if not self._signature_holds(grant):
                raise ApprovalError("approval_forged")
            self._append({"type": "grant", "grant": _grant_fields(grant)})
            del self._pending[grant.request_id]
            self._hold_grant(grant)

    def consume(self, grant: ApprovalGrant, operation: Operation) -> None:
        with self._lock:
            reason = self._violation(grant, operation)
            if reason is not None:
                raise MediationDenied(reason)
            self._record_consumption(grant.request_id)

    def usable_grant_reason(self, operation: Operation) -> str | None:
        with self._lock:
            usable, refusal = self._usable_grant(operation)
        return None if usable is not None else refusal

    def consume_for_execution(self, operation: Operation) -> None:
        with self._lock:
            usable, refusal = self._usable_grant(operation)
            if usable is not None:
                self._record_consumption(usable.request_id)
                return
        raise MediationDenied(refusal)

    def _usable_grant(self, operation: Operation) -> tuple[ApprovalGrant | None, str]:
        target = (operation.route, operation.payload_digest)
        targeted = self._grants_by_target.get(target)
        if not targeted:
            return None, "approval_missing"
        oldest = targeted[0]
        oldest_refusal = self._violation(oldest, operation)
        if oldest_refusal is None:
            return oldest, ""
        for grant in self._open_grants_by_target.get(target, {}).values():
            if grant is not oldest and self._violation(grant, operation) is None:
                return grant, ""
        return None, oldest_refusal

    def _hold_grant(self, grant: ApprovalGrant) -> None:
        request = self._requests[grant.request_id]
        target = (request.route, request.payload_digest)
        self._grants_by_target.setdefault(target, []).append(grant)
        if grant.request_id not in self._consumed:
            self._open_grants_by_target.setdefault(target, {})[grant.request_id] = grant

    def _close_grant(self, request_id: str) -> None:
        self._consumed.add(request_id)
        request = self._requests[request_id]
        target = (request.route, request.payload_digest)
        self._open_grants_by_target.get(target, {}).pop(request_id, None)

    def _append(self, record: Mapping[str, Any]) -> None:
        if self._state is None:
            return
        try:
            self._state.append(record)
        except StateLogFailed as error:
            raise ApprovalError(RefusalReason.APPROVAL_STATE_UNAVAILABLE) from error.__cause__

    def _record_consumption(self, request_id: str) -> None:
        try:
            self._append({"type": "consume", "request_id": request_id})
        except ApprovalError:
            raise MediationDenied(RefusalReason.APPROVAL_STATE_UNAVAILABLE) from None
        self._close_grant(request_id)

    def _restore(self, records: Sequence[Mapping[str, Any]]) -> None:
        for index, record in enumerate(records):
            try:
                self._restore_record(record)
            except (KeyError, TypeError, ValueError) as error:
                raise ApprovalStateInvalid(f"record {index} is not restorable") from error

    def _restore_record(self, record: Mapping[str, Any]) -> None:
        try:
            kind = RecordType(record["type"])
        except ValueError:
            raise ValueError("core/mediation/authorization.py: unknown record type") from None
        if kind is RecordType.REQUEST:
            request = _request_from_record(record)
            if request.request_id in self._requests:
                raise ValueError("core/mediation/authorization.py: request recorded twice")
            self._register_request(request)
        elif kind is RecordType.DECISION:
            self._restore_decision(record)
        elif kind is RecordType.GRANT:
            self._restore_grant(_grant_from_fields(record["grant"]))
        elif kind is RecordType.CONSUME:
            request_id = require_text(
                "core/mediation/authorization.py", "text", record["request_id"]
            )
            if request_id not in self._requests or request_id in self._consumed:
                raise ValueError(
                    "core/mediation/authorization.py: consumption does not match an open approval"
                )
            self._close_grant(request_id)

    def _restore_decision(self, record: Mapping[str, Any]) -> None:
        request_id = require_text("core/mediation/authorization.py", "text", record["request_id"])
        decision = Decision(
            require_text("core/mediation/authorization.py", "text", record["decision"])
        )
        request = self._requests[request_id]
        if request_id in self._decisions:
            raise ValueError(
                "core/mediation/authorization.py: restore_decision: request decided twice"
            )
        self._decisions[request_id] = decision
        if decision is Decision.REJECTED:
            if record["template"] is not None:
                raise ValueError(
                    "core/mediation/authorization.py: restore_decision: a rejection carries no "
                    "grant template"
                )
            return
        template = _grant_from_fields(record["template"])
        if template.request_id != request_id or template.request_digest != request.digest:
            raise ValueError(
                "core/mediation/authorization.py: restore_decision: template does not describe its "
                "request"
            )
        if template.issuer_id != "" or template.tag != "":
            raise ValueError(
                "core/mediation/authorization.py: restore_decision: template must be unsigned"
            )
        self._pending[request_id] = template

    def _restore_grant(self, grant: ApprovalGrant) -> None:
        template = self._pending.get(grant.request_id)
        if template is None or replace(grant, issuer_id="", tag="") != template:
            raise ValueError(
                "core/mediation/authorization.py: restore_grant: grant does not match a pending "
                "decision"
            )
        if not self._signature_holds(grant):
            raise ValueError(
                "core/mediation/authorization.py: restore_grant: restored grant signature does not "
                "verify"
            )
        del self._pending[grant.request_id]
        self._hold_grant(grant)

    def _signature_holds(self, grant: ApprovalGrant) -> bool:
        return payload_signature_holds(self._verifier, lambda: grant_payload(grant), grant.tag)

    def _violation(self, grant: ApprovalGrant, operation: Operation) -> str | None:
        if self._state is not None and self._state.failed:
            return RefusalReason.APPROVAL_STATE_UNAVAILABLE
        request = self._requests.get(grant.request_id)
        if request is None or not self._signature_holds(grant):
            return RefusalReason.APPROVAL_FORGED
        if grant.request_id in self._consumed:
            return RefusalReason.APPROVAL_CONSUMED
        if self._clock() >= grant.expires_at:
            return RefusalReason.APPROVAL_EXPIRED
        if grant.policy_version != self._policy_version:
            return RefusalReason.APPROVAL_POLICY_MISMATCH
        if request.route != operation.route:
            return RefusalReason.APPROVAL_ROUTE_MISMATCH
        if request.payload_digest != operation.payload_digest:
            return RefusalReason.APPROVAL_PAYLOAD_MISMATCH
        if request.requester != operation.principal.requester:
            return RefusalReason.APPROVAL_REQUESTER_MISMATCH
        if request.tenant_id != operation.principal.tenant_id:
            return RefusalReason.APPROVAL_TENANT_MISMATCH
        return None


class ApprovalRule:
    def __init__(self, ledger: ApprovalLedger) -> None:
        self._ledger = ledger

    def __call__(self, operation: Operation) -> str | None:
        if not self._ledger.requirements.requires(operation.route):
            return None
        return self._ledger.usable_grant_reason(operation)


ConsumptionHook = Callable[[Operation], str | None]
AsyncConsumptionHook = Callable[[Operation], Awaitable[str | None]]


class ApprovedAdapter:
    def __init__(
        self,
        adapter: Adapter,
        ledger: ApprovalLedger,
        route: Route,
        on_consumed: ConsumptionHook | AsyncConsumptionHook | None = None,
    ) -> None:
        self._adapter = adapter
        self._ledger = ledger
        self._route = route
        self._on_consumed = on_consumed

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        try:
            self._admit(content, operation)
            await self._record_consumption(operation)
        except DeniedBeforeDispatch:
            raise
        except MediationDenied as denial:
            raise DeniedBeforeDispatch(denial.reason) from denial
        return await self._adapter(content, operation)

    def _admit(self, content: bytes, operation: Operation) -> None:
        if operation.route != self._route:
            raise MediationDenied("approval_route_mismatch")
        if digest_of_bytes(content) != operation.payload_digest:
            raise MediationDenied("approval_payload_mismatch")
        self._ledger.consume_for_execution(operation)

    async def _record_consumption(self, operation: Operation) -> None:
        if self._on_consumed is None:
            return
        try:
            outcome = self._on_consumed(operation)
            refusal = await outcome if inspect.isawaitable(outcome) else outcome
        except Exception as error:
            raise MediationDenied(RefusalReason.CONSUMPTION_RECORD_FAILED) from error
        if refusal is not None:
            raise MediationDenied(refusal)


def approved(
    adapter: Adapter,
    ledger: ApprovalLedger,
    route: Route,
    on_consumed: ConsumptionHook | AsyncConsumptionHook | None = None,
) -> ApprovedAdapter:
    return ApprovedAdapter(adapter, ledger, route, on_consumed)
