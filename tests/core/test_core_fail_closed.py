import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.labels import LabelAuthority
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent._internal.runtime.policy.holder import PolicyHolder
from tystio.agent._internal.runtime.runs.run_identity import (
    MAX_SEQUENCE,
    AdmittedRun,
    ExternalRunId,
    OpenRuns,
    RunIdentity,
    RunSequence,
)
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.storage.state_log import FileStateLog
from tystio.agent.kernel.digest import JsonRefused, exact_json, snapshot_of, strict_json
from tystio.agent.kernel.effects.errors import JournalUnavailable
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.kernel.environment import EnvironmentEvidence, EnvironmentVerifier
from tystio.agent.kernel.labels import (
    ClassificationLevel,
    DeclassificationGrant,
    Declassifier,
    LabelError,
    SecurityLabel,
    declassification_payload,
)
from tystio.agent.kernel.operation import MediationDenied, Operation, OperationKind
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.kernel.policy.bundle import (
    BundleRejected,
    BundleRejection,
    PolicyBundle,
    RelaxationApproval,
)
from tystio.agent.kernel.policy.codec import decode_bundle, encode_bundle, signed_bytes
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.kernel.principal import PrincipalContext, PrincipalRef
from tystio.agent.kernel.reasons import RefusalReason
from tystio.agent.kernel.signing import HmacVerifier, hmac_tag
from tystio.agent.kernel.text import shortened
from tystio.agent.platform.authorization import (
    ApprovalError,
    ApprovalLedger,
    ApprovalRequirement,
    ApprovalRequirements,
    Decision,
    grant_payload,
)
from tystio.agent.ports.state_log import StateMode

KEY = b"k" * 32
START = datetime(2026, 1, 1, tzinfo=UTC)
ROUTE = (OperationKind.TOOL_CALL, "pay", "send")
ALICE = PrincipalRef("user", "alice")
BOB = PrincipalRef("user", "bob")
PRINCIPAL = PrincipalContext(ALICE, PrincipalRef("agent", "a"), PrincipalRef("service", "s"), "t1")
LONE_SURROGATE = "\ud800"
SEQUENCE = RunSequence()


def clock() -> datetime:
    return START


@pytest.mark.parametrize("text", ['{"limit": 1e999}', "[-1e999]", "1E400", '{"a": [2.5e308]}'])
def test_strict_json_refuses_a_number_that_overflows_to_infinity(text: str) -> None:
    with pytest.raises(JsonRefused, match="overflows a float to Infinity"):
        strict_json(text)


def test_strict_json_still_reads_the_largest_finite_floats() -> None:
    assert strict_json("[1.7976931348623157e308, -1.5e300, 0.5]") == [
        1.7976931348623157e308,
        -1.5e300,
        0.5,
    ]
    assert exact_json("[0.5]") == [0.5]


def ledger_on(state_log: FileStateLog | None, mode: StateMode | None = None) -> ApprovalLedger:
    return ApprovalLedger(
        verifier=HmacVerifier(KEY),
        clock=clock,
        policy_version="p1",
        requirements=ApprovalRequirements(
            {ROUTE: ApprovalRequirement(frozenset({BOB}), timedelta(hours=1))}
        ),
        state_log=state_log,
        state_mode=mode,
    )


def approved_operation(ledger: ApprovalLedger) -> Operation:
    request = ledger.request(ALICE, ROUTE, "d" * 64, tenant_id="t1")
    template = ledger.decide(request, BOB, Decision.APPROVED)
    assert template is not None
    grant = replace(template, issuer_id="issuer")
    ledger.accept_grant(replace(grant, tag=hmac_tag(KEY, grant_payload(grant))))
    return Operation(OperationKind.TOOL_CALL, PRINCIPAL, "pay", "send", "d" * 64)


@pytest.mark.parametrize(
    ("requester", "payload_digest", "tenant_id"),
    [
        (PrincipalRef("user", "mal" + LONE_SURROGATE), "e" * 64, "t1"),
        (PrincipalRef(LONE_SURROGATE, "mal"), "e" * 64, "t1"),
        (ALICE, LONE_SURROGATE, "t1"),
        (ALICE, "e" * 64, "t" + LONE_SURROGATE),
    ],
)
def test_an_unencodable_approval_request_is_refused_without_failing_the_state_log(
    tmp_path: Path, requester: PrincipalRef, payload_digest: str, tenant_id: str
) -> None:
    ledger = ledger_on(FileStateLog(tmp_path / "approvals.log"), StateMode.BOOTSTRAP)
    operation = approved_operation(ledger)
    with pytest.raises(ApprovalError, match="approval_field_unencodable") as refused:
        ledger.request(requester, ROUTE, payload_digest, tenant_id=tenant_id)
    assert refused.value.reason == RefusalReason.APPROVAL_FIELD_UNENCODABLE
    assert ledger.usable_grant_reason(operation) is None
    ledger.request(ALICE, ROUTE, "f" * 64, tenant_id="t1")
    ledger.consume_for_execution(operation)


def test_an_unencodable_approval_request_is_refused_without_a_state_log() -> None:
    ledger = ledger_on(None)
    with pytest.raises(ApprovalError, match="approval_field_unencodable"):
        ledger.request(PrincipalRef("user", LONE_SURROGATE), ROUTE, "e" * 64, tenant_id="t1")


def test_an_approval_request_for_a_tenant_that_is_not_a_string_is_refused() -> None:
    with pytest.raises(ValueError, match="tenant_id: must be a string"):
        ledger_on(None).request(ALICE, ROUTE, "e" * 64, tenant_id=None)  # type: ignore[arg-type]


def test_a_decision_on_an_equal_request_in_another_zone_restores(tmp_path: Path) -> None:
    path = tmp_path / "approvals.log"
    state_log = FileStateLog(path)
    ledger = ledger_on(state_log, StateMode.BOOTSTRAP)
    request = ledger.request(ALICE, ROUTE, "d" * 64, tenant_id="t1")
    elsewhere = replace(
        request, expires_at=request.expires_at.astimezone(timezone(timedelta(hours=9)))
    )
    assert elsewhere == request
    assert elsewhere.digest != request.digest
    template = ledger.decide(elsewhere, BOB, Decision.APPROVED)
    assert template is not None
    assert template.request_digest == request.digest
    state_log.close()
    restored = ledger_on(FileStateLog(path), StateMode.RESTORE)
    assert restored.decision_of(request.request_id) is Decision.APPROVED


class DownJournal(InMemoryJournal):
    def __init__(self) -> None:
        super().__init__()
        self.down_on: set[EffectState] = set()

    def append(self, effect_id: str, state: EffectState) -> None:
        if state in self.down_on:
            raise OSError(f"journal down writing {state.value}")
        super().append(effect_id, state)


def kernel_with(journal: InMemoryJournal, capacity: int) -> tuple[Kernel, ManagedEffect, str]:
    identity = SEQUENCE.allocate(ExternalRunId(START, f"run-{id(journal)}"))
    open_runs = OpenRuns()
    open_runs.admit(identity, max_open=4, max_suspended=4)

    async def adapter(content: bytes, operation: Operation) -> bytes:
        return b'"ok"'

    kernel = Kernel(
        adapters={ROUTE: adapter},
        rules=[],
        clock=clock,
        permit_ttl=timedelta(minutes=5),
        open_runs=open_runs,
        max_outstanding_permits=capacity,
    )
    return kernel, ManagedEffect(kernel, journal, {}), identity.key


@pytest.mark.parametrize("state", [EffectState.AUTHORIZED, EffectState.DISPATCHED])
async def test_a_journal_failure_before_dispatch_returns_the_permit(state: EffectState) -> None:
    journal = DownJournal()
    kernel, effects, run_key = kernel_with(journal, capacity=2)
    payload = snapshot_of({"amount": "1"})
    operation = Operation(
        OperationKind.TOOL_CALL, PRINCIPAL, "pay", "send", payload.digest, run_id=run_key
    )
    journal.down_on = {state}
    for index in range(3):
        with pytest.raises(JournalUnavailable):
            await effects.run(operation, payload, effect_id=f"effect-{index}")
    assert kernel._outstanding == {}
    journal.down_on = set()
    outcome = await effects.run(operation, payload, effect_id="after")
    assert outcome.state is EffectState.CONFIRMED


async def test_a_cancelled_permit_cannot_be_executed_and_another_executor_cannot_cancel() -> None:
    kernel, _, run_key = kernel_with(InMemoryJournal(), capacity=1)
    payload = snapshot_of({"amount": "1"})
    operation = Operation(
        OperationKind.TOOL_CALL, PRINCIPAL, "pay", "send", payload.digest, run_id=run_key
    )
    permit = kernel.authorize(operation, executor="owner")
    kernel.cancel(permit.permit_id, "someone-else")
    kernel.cancel("unknown-permit", "owner")
    with pytest.raises(MediationDenied, match="permit_capacity_exceeded"):
        kernel.authorize(operation, executor="owner")
    kernel.cancel(permit.permit_id, "owner")
    with pytest.raises(MediationDenied, match="permit_unknown_or_consumed"):
        await kernel.execute(permit.permit_id, payload, "owner")
    assert await kernel.execute(kernel.authorize(operation).permit_id, payload) == b'"ok"'
    await asyncio.sleep(0)


def bundle(version: int = 1, bundle_id: str = "b", **changes: Any) -> PolicyBundle:
    unsigned = PolicyBundle(
        bundle_id,
        version,
        START,
        START + timedelta(days=1),
        START + timedelta(days=2),
        changes.pop("layers", (PolicyLayer("base"),)),
        **changes,
    )
    return replace(unsigned, tag=hmac_tag(KEY, signed_bytes(unsigned)))


@pytest.mark.parametrize("held", [False, True])
def test_an_unserialisable_bundle_is_forged_rather_than_a_crash(held: bool) -> None:
    holder = PolicyHolder(HmacVerifier(KEY), clock)
    if held:
        holder.offer(bundle())
    raw = encode_bundle(bundle(2)).replace(b'"bundle_id":"b"', b'"bundle_id":"b\\ud800"')
    decoded = decode_bundle(raw)
    assert decoded.bundle_id == "b" + LONE_SURROGATE
    with pytest.raises(BundleRejected) as rejected:
        holder.offer(decoded)
    assert rejected.value.reason is BundleRejection.FORGED


def test_an_unserialisable_relaxation_approval_is_not_an_approval() -> None:
    strict = (PolicyLayer("base", forbidden_permissions=frozenset({Permission("pay", "send")})),)
    holder = PolicyHolder(HmacVerifier(KEY), clock, relaxation_verifier=HmacVerifier(KEY))
    holder.offer(bundle(layers=strict))
    approval = RelaxationApproval("b" + LONE_SURROGATE, 1, 2, "0" * 64, "00")
    with pytest.raises(BundleRejected) as rejected:
        holder.offer(bundle(2), approval)
    assert rejected.value.reason is BundleRejection.RELAXATION_NOT_APPROVED


@pytest.mark.parametrize(
    ("bundle_id", "version", "problem"),
    [
        ("x" + LONE_SURROGATE, 7, "bundle_id: is not valid UTF-8"),
        (7, 1, "bundle_id: must be a string"),
        ("b", True, "version: must be an integer"),
        ("b", "1", "version: must be an integer"),
    ],
)
def test_a_revocation_the_log_cannot_hold_is_refused_before_it_fails_the_log(
    tmp_path: Path, bundle_id: Any, version: Any, problem: str
) -> None:
    holder = PolicyHolder(
        HmacVerifier(KEY),
        clock,
        state_log=FileStateLog(tmp_path / "policy.log"),
        state_mode=StateMode.BOOTSTRAP,
    )
    holder.offer(bundle())
    with pytest.raises(ValueError, match=f"_internal/runtime/policy/holder.py: revoke: {problem}"):
        holder.revoke(bundle_id, version)
    assert holder.pending_revocations == frozenset()
    holder.offer(bundle(2))
    holder.revoke("b", 2)
    assert holder.denial_reason(ROUTE) == "bundle_revoked"


def test_an_unserialisable_declassification_is_a_label_error() -> None:
    authority = LabelAuthority("issuer", HmacVerifier(KEY), {}, open_runs=OpenRuns())
    grant = DeclassificationGrant(
        "run" + LONE_SURROGATE, "d" * 64, "dc", SecurityLabel(), SecurityLabel(), "issuer", "00"
    )
    with pytest.raises(LabelError, match="declassification: tag does not verify"):
        authority.accept_declassification(grant)


def test_a_declassification_for_a_run_that_is_not_open_is_a_label_error() -> None:
    declassifier = Declassifier(
        "dc", SecurityLabel(ClassificationLevel.RESTRICTED), SecurityLabel()
    )
    authority = LabelAuthority(
        "issuer", HmacVerifier(KEY), {"dc": declassifier}, open_runs=OpenRuns()
    )
    unsigned = DeclassificationGrant(
        "gone", "d" * 64, "dc", SecurityLabel(), SecurityLabel(), "issuer", ""
    )
    grant = replace(unsigned, tag=hmac_tag(KEY, declassification_payload(unsigned)))
    with pytest.raises(LabelError, match="declassification: run is not open"):
        authority.accept_declassification(grant)
    assert authority.approved_for("gone", "d" * 64) is None


def test_unserialisable_environment_evidence_is_forged_rather_than_a_crash() -> None:
    evidence = EnvironmentEvidence(
        "env" + LONE_SURROGATE, frozenset(), "issuer", START, START + timedelta(hours=1), "00"
    )
    verifier = EnvironmentVerifier({"issuer": HmacVerifier(KEY)}, clock)
    assert verifier.check(evidence, "env", frozenset()) == RefusalReason.EVIDENCE_FORGED


def identity_record(**changes: Any) -> dict[str, Any]:
    record = {
        "domain": "0" * 32,
        "sequence": 1,
        "started_at": START.isoformat(),
        "external_id": "run",
    }
    return {**record, **changes}


@pytest.mark.parametrize("external_id", [7, True, ["a"], {"k": 1}, 1.5, ""])
def test_a_run_identity_record_needs_a_text_external_id(external_id: Any) -> None:
    with pytest.raises(ValueError, match="external_id: must be a non-empty string"):
        RunIdentity.from_record(identity_record(external_id=external_id))
    with pytest.raises(ValueError, match="external_id: must be a non-empty string"):
        ExternalRunId(START, external_id)


def test_a_run_identity_sequence_stops_at_the_largest_one_a_sequence_issues() -> None:
    assert RunIdentity.from_record(identity_record(sequence=MAX_SEQUENCE)).sequence == MAX_SEQUENCE
    for sequence in (MAX_SEQUENCE + 1, 2**70, 0):
        with pytest.raises(ValueError, match=f"sequence: must be from 1 to {MAX_SEQUENCE}"):
            RunIdentity.from_record(identity_record(sequence=sequence))


@pytest.mark.parametrize("limit", [0, -1, -5])
def test_text_shortened_below_one_character_is_empty(limit: int) -> None:
    assert shortened("abcdef", limit) == ""
    assert shortened("", limit) == ""


def test_run_state_made_while_another_caller_puts_one_keeps_the_first() -> None:
    identity = SEQUENCE.allocate(ExternalRunId(START, "state-race"))
    scope = AdmittedRun(identity.key, identity)
    first: dict[str, str] = {}

    def racing() -> dict[str, str]:
        scope.state("grants", lambda: first)["d1"] = "grant"
        return {}

    assert scope.state("grants", racing) is first
    assert scope.peek("grants") == {"d1": "grant"}


@pytest.mark.parametrize("limit", [0, True, 1.5, "3"])
def test_the_live_request_limit_must_be_a_whole_number(limit: Any) -> None:
    with pytest.raises(ValueError, match="max_live_requests: must be at least 1"):
        ApprovalLedger(
            verifier=HmacVerifier(KEY),
            clock=clock,
            policy_version="p1",
            requirements=ApprovalRequirements({}),
            max_live_requests=limit,
        )


@pytest.mark.parametrize("limit", [1.5, "3"])
def test_the_settled_limit_must_be_a_whole_number(limit: Any) -> None:
    with pytest.raises(ValueError, match="max_settled must be at least 1"):
        InMemoryJournal(max_settled=limit)
