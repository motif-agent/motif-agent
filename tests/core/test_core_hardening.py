import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent._internal.runtime.policy.holder import PolicyHolder
from tystio.agent._internal.runtime.receipts import ReceiptAuthority
from tystio.agent._internal.runtime.runs.run_identity import (
    ExternalRunId,
    OpenRuns,
    RunAdmissionRefused,
    RunIdentity,
    RunSequence,
)
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.trust.authoring import seal
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.dimensions import AssuranceRegistry, RegistryError
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.kernel.evidence import EvidenceStatus
from tystio.agent.kernel.operation import (
    DeniedBeforeDispatch,
    MediationDenied,
    Operation,
    OperationKind,
)
from tystio.agent.kernel.policy.bundle import (
    BundleRejected,
    BundleRejection,
    PolicyBundle,
    RiskTier,
    RouteRisk,
)
from tystio.agent.kernel.policy.codec import decode_bundle, encode_bundle
from tystio.agent.kernel.policy.layers import EffectivePolicy, PolicyLayer
from tystio.agent.kernel.receipts import (
    Receipt,
    ReceiptRecordRefused,
    ReceiptState,
    Verdict,
    signed_receipt_bytes,
)
from tystio.agent.kernel.release import Requirement
from tystio.agent.kernel.signing import HmacVerifier
from tystio.agent.sdk.execution.development import VirtualClock
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from tystio.agent.sdk.security.signing import HmacSigner
from waiting import park

KEY = b"k" * 32
ROUTE = (OperationKind.TOOL_CALL, "mail", "send")
START = datetime(2026, 1, 1, tzinfo=UTC)


SEQUENCE = RunSequence()


def identity(name: str) -> RunIdentity:
    return SEQUENCE.allocate(ExternalRunId(START, name))


def operation(run_key: str, payload: Any) -> Operation:
    return Operation(
        kind=ROUTE[0],
        principal=DEFAULT_PRINCIPAL,
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=snapshot_of(payload).digest,
        run_id=run_key,
        operation_id=f"op-{run_key}",
    )


def effects_with(adapter: Any, *, rules: tuple[Any, ...] = ()) -> tuple[ManagedEffect, OpenRuns]:
    runs = OpenRuns()
    kernel = Kernel(
        adapters={ROUTE: adapter},
        rules=list(rules),
        clock=VirtualClock(),
        permit_ttl=timedelta(seconds=30),
        open_runs=runs,
    )
    return ManagedEffect(kernel, InMemoryJournal(), {}), runs


def admitted(runs: OpenRuns, name: str) -> str:
    issued = identity(name)
    runs.admit(issued, max_open=10, max_suspended=10)
    return issued.key


async def test_a_cancelled_dispatch_is_recorded_as_unknown() -> None:
    async def slow(content: bytes, op: Operation) -> bytes:
        await park()
        return b"{}"

    effects, runs = effects_with(slow)
    key = admitted(runs, "run-1")
    payload = snapshot_of({"to": "a"})
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(
            effects.run(operation(key, {"to": "a"}), payload, effect_id="e1"), 0.05
        )
    assert effects.journal.state_of("e1") is EffectState.UNKNOWN


async def test_a_denial_raised_after_the_adapter_started_is_unknown() -> None:
    sent: list[bytes] = []

    async def sends_then_denies(content: bytes, op: Operation) -> bytes:
        sent.append(content)
        raise MediationDenied("nested_call_denied")

    effects, runs = effects_with(sends_then_denies)
    key = admitted(runs, "run-1")
    outcome = await effects.run(
        operation(key, {"to": "a"}), snapshot_of({"to": "a"}), effect_id="e1"
    )
    assert sent
    assert outcome.state is EffectState.UNKNOWN


async def test_a_denial_before_the_wrapped_adapter_runs_stays_retryable() -> None:
    async def refuses(content: bytes, op: Operation) -> bytes:
        raise DeniedBeforeDispatch("approval_missing")

    effects, runs = effects_with(refuses)
    key = admitted(runs, "run-1")
    outcome = await effects.run(
        operation(key, {"to": "a"}), snapshot_of({"to": "a"}), effect_id="e1"
    )
    assert outcome.state is EffectState.FAILED


async def test_a_rule_that_raises_abandons_the_intent() -> None:
    async def never(content: bytes, op: Operation) -> bytes:
        raise AssertionError("must not run")

    def broken_rule(op: Operation) -> str | None:
        raise RuntimeError("rule bug")

    effects, runs = effects_with(never, rules=(broken_rule,))
    key = admitted(runs, "run-1")
    with pytest.raises(Exception, match="rule"):
        await effects.run(operation(key, {"to": "a"}), snapshot_of({"to": "a"}), effect_id="e1")
    assert effects.journal.state_of("e1") is EffectState.ABANDONED


def test_max_suspended_counts_suspended_runs_only() -> None:
    runs = OpenRuns()
    keys = []
    for name in ("a", "b", "c"):
        issued = identity(name)
        runs.admit(issued, max_open=10, max_suspended=2)
        keys.append(issued.key)
    for key in keys[:2]:
        runs.suspend(key)
    with pytest.raises(RunAdmissionRefused, match="suspended"):
        runs.admit(identity("d"), max_open=10, max_suspended=2)


async def test_the_kernel_refuses_work_for_a_suspended_run() -> None:
    async def adapter(content: bytes, op: Operation) -> bytes:
        return b"{}"

    effects, runs = effects_with(adapter)
    key = admitted(runs, "run-1")
    runs.suspend(key)
    with pytest.raises(MediationDenied, match="^run_not_open$"):
        effects._kernel.authorize(operation(key, {"to": "a"}))


async def test_a_permit_repr_hides_its_bearer_token() -> None:
    async def adapter(content: bytes, op: Operation) -> bytes:
        return b"{}"

    effects, runs = effects_with(adapter)
    permit = effects._kernel.authorize(operation(admitted(runs, "run-1"), {"to": "a"}))
    assert permit.permit_id not in repr(permit)
    assert "permit_id" not in repr(permit)


def test_not_applicable_is_accepted_for_a_dimension_named_only_by_a_requirement() -> None:
    registry = AssuranceRegistry()
    registry.register("pii.masked", owner="pii", allows_not_applicable=True)
    policy = EffectivePolicy(
        required_dimensions=frozenset(),
        allowed_permissions=None,
        forbidden_permissions=frozenset(),
        requirements=frozenset({Requirement("pii.masked")}),
    )
    assert "pii.masked" in policy.release_policy(registry).accepted_not_applicable


def test_a_dimension_id_with_a_trailing_newline_is_refused() -> None:
    with pytest.raises(RegistryError, match="must be '<namespace>.<name>'"):
        AssuranceRegistry().register("a.b\n", owner="a")


def bundle(version: int, layers: tuple[PolicyLayer, ...] = ()) -> PolicyBundle:
    return seal(
        HmacSigner(KEY),
        PolicyBundle(
            bundle_id="central",
            version=version,
            issued_at=START,
            soft_expires_at=START + timedelta(hours=1),
            hard_expires_at=START + timedelta(hours=4),
            layers=layers or (PolicyLayer("org"),),
            route_risks=(),
            default_risk=RiskTier.HIGH,
        ),
    )


def test_the_minimum_version_itself_is_accepted() -> None:
    holder = PolicyHolder(HmacVerifier(KEY), lambda: START, minimum_version=3)
    with pytest.raises(BundleRejected, match="rejection: rollback$"):
        holder.offer(bundle(2))
    holder.offer(bundle(3))


def test_a_huge_integer_in_a_bundle_is_malformed_not_an_overflow() -> None:
    requirement = Requirement("core.a", max_age=timedelta(seconds=1))
    raw = json.loads(
        encode_bundle(bundle(1, (PolicyLayer("org", requirements=frozenset({requirement})),)))
    )

    def inflate(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key.startswith("max_age") and isinstance(value, int):
                    node[key] = 10**30
                inflate(value)
        elif isinstance(node, list):
            for item in node:
                inflate(item)

    inflate(raw)
    with pytest.raises(BundleRejected) as rejected:
        decode_bundle(json.dumps(raw).encode())
    assert rejected.value.reason is BundleRejection.MALFORMED


class EverythingRevoked:
    def status_of(self, digest: str) -> EvidenceStatus:
        return EvidenceStatus.REVOKED


def signed_receipt(**changes: Any) -> Receipt:
    unsigned = Receipt(
        subject_digest="s" * 64,
        context_digest="context",
        verifier_id="v",
        verifier_version="1",
        dimension_id="core.a",
        verdict=Verdict.PASS,
        issuer_id="issuer",
        policy_version="p",
        issued_at=START,
        expires_at=START + timedelta(minutes=5),
        tag="",
    )
    receipt = replace(unsigned, **changes)
    return replace(receipt, tag=HmacSigner(KEY).sign(signed_receipt_bytes(receipt)))


def authority(**options: Any) -> ReceiptAuthority:
    return ReceiptAuthority(
        issuer_id="issuer",
        verifier=HmacVerifier(KEY),
        clock=lambda: START,
        qualified=frozenset({("v", "1", "core.a")}),
        policy_version="p",
        open_runs=OpenRuns(),
        **options,
    )


def test_a_receipt_with_no_evidence_record_is_not_valid_when_evidence_is_checked() -> None:
    receipt = signed_receipt()
    assert authority().state_of(receipt) is ReceiptState.VALID
    checked = authority(evidence_view=EverythingRevoked())
    assert checked.state_of(receipt) is ReceiptState.EVIDENCE_INVALID


def test_a_receipt_supersedes_only_an_earlier_replaceable_run_of_the_same_check() -> None:
    held = signed_receipt(verdict=Verdict.UNKNOWN, issued_at=START)
    newer = signed_receipt(issued_at=START + timedelta(seconds=1))
    older = signed_receipt(issued_at=START - timedelta(seconds=1))
    judge = authority()
    assert judge.supersedes(held, newer)
    assert not judge.supersedes(held, held)
    assert not judge.supersedes(held, older)
    assert not judge.supersedes(signed_receipt(), newer)
    assert not judge.supersedes(held, signed_receipt(verifier_id="other"))
    with pytest.raises(ReceiptRecordRefused, match="not_a_newer_check"):
        judge.supersede("run", held, older)


def test_an_unserialisable_receipt_is_forged_rather_than_a_crash() -> None:
    receipt = replace(signed_receipt(), verifier_id="\ud800")
    assert authority().state_of(receipt) is ReceiptState.FORGED


def test_delegation_issuers_cannot_contain_the_replay_key_separator() -> None:
    from datetime import UTC, datetime

    from tystio.agent.kernel.principal import DelegationProofVerifier
    from tystio.agent.kernel.signing import HmacVerifier

    def clock() -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC)

    verifier = HmacVerifier(b"k" * 32)
    with pytest.raises(ValueError, match="contain ':'"):
        DelegationProofVerifier({"org:team": verifier}, clock)
    DelegationProofVerifier({"org-team": verifier}, clock)


ROUTE_RISK = RouteRisk((OperationKind.TOOL_CALL, "documents", "search"), RiskTier.LOW)


@pytest.mark.parametrize(
    "path",
    [(), ("layers", 0), ("layers", 0, "requirements", 0), ("route_risks", 0)],
    ids=["bundle", "layer", "requirement", "route_risk"],
)
def test_a_field_this_release_does_not_know_is_refused(path: tuple[Any, ...]) -> None:
    requirement = Requirement("core.a")
    layer = PolicyLayer("org", requirements=frozenset({requirement}))
    signed = bundle(1, (layer,))
    raw = json.loads(encode_bundle(replace(signed, route_risks=(ROUTE_RISK,))))
    node = raw
    for step in path:
        node = node[step]
    node["added_later"] = True
    with pytest.raises(BundleRejected) as rejected:
        decode_bundle(json.dumps(raw).encode())
    assert rejected.value.reason is BundleRejection.MALFORMED
    assert "unknown fields ['added_later']" in str(rejected.value.__cause__)


def test_a_bundle_this_release_wrote_decodes_to_itself() -> None:
    signed = bundle(1, (PolicyLayer("org", requirements=frozenset({Requirement("core.a")})),))
    assert decode_bundle(encode_bundle(signed)) == signed
