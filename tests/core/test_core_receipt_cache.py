from dataclasses import replace
from datetime import UTC, datetime, timedelta

from tystio.agent._internal.runtime.receipts import ReceiptAuthority
from tystio.agent._internal.runtime.release import ReleaseGate
from tystio.agent._internal.runtime.runs.run_identity import OpenRuns
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.receipts import Receipt, ReceiptState, Verdict, signed_receipt_bytes
from tystio.agent.kernel.release import ReleaseDecision, ReleasePolicy
from tystio.agent.kernel.signing import FIXED_KEY_STATE, HmacVerifier, hmac_tag, key_state_of

KEY = b"k" * 32
START = datetime(2026, 1, 1, tzinfo=UTC)
SUBJECT = snapshot_of({"answer": 1})


class RevocableVerifier:
    def __init__(self) -> None:
        self.revoked = False
        self.checks = 0

    def verify(self, payload: bytes, tag: str) -> bool:
        self.checks += 1
        return not self.revoked and HmacVerifier(KEY).verify(payload, tag)


class StatedVerifier(RevocableVerifier):
    def key_state(self, tag: str) -> object:
        return ("key-1", self.revoked)


class UnstatedVerifier(RevocableVerifier):
    def key_state(self, tag: str) -> object:
        raise LookupError("key store unreachable")


def authority(verifier: object) -> ReceiptAuthority:
    return ReceiptAuthority(
        issuer_id="issuer",
        verifier=verifier,  # type: ignore[arg-type]
        clock=lambda: START,
        qualified=frozenset({("v", "1", "core.a")}),
        policy_version="p",
        open_runs=OpenRuns(),
    )


def signed() -> Receipt:
    unsigned = Receipt(
        subject_digest=SUBJECT.digest,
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
    return replace(unsigned, tag=hmac_tag(KEY, signed_receipt_bytes(unsigned)))


def test_a_verifier_that_states_no_key_state_is_asked_every_time() -> None:
    verifier = RevocableVerifier()
    checker = authority(verifier)
    receipt = signed()
    for _ in range(3):
        assert checker.state_of(receipt) is ReceiptState.VALID
    assert verifier.checks == 3
    assert checker._authenticated == {}


def test_a_revoked_key_forges_a_receipt_that_was_authenticated_before() -> None:
    verifier = RevocableVerifier()
    checker = authority(verifier)
    gate = ReleaseGate(checker)
    policy = ReleasePolicy(frozenset({"core.a"}))
    receipt = signed()
    assert gate.release(SUBJECT, [receipt], policy).decision is ReleaseDecision.RELEASE
    verifier.revoked = True
    assert checker.state_of(receipt) is ReceiptState.FORGED
    result = gate.release(SUBJECT, [receipt], policy)
    assert (result.decision, result.reason) == (ReleaseDecision.BLOCK, "forged_receipt:core.a")


def test_a_stated_key_state_is_remembered_until_it_changes() -> None:
    verifier = StatedVerifier()
    checker = authority(verifier)
    receipt = signed()
    for _ in range(5):
        assert checker.state_of(receipt) is ReceiptState.VALID
    assert verifier.checks == 1
    verifier.revoked = True
    assert checker.state_of(receipt) is ReceiptState.FORGED
    assert checker.state_of(receipt) is ReceiptState.FORGED
    assert verifier.checks == 3
    verifier.revoked = False
    assert checker.state_of(receipt) is ReceiptState.VALID
    assert verifier.checks == 3


def test_a_key_state_that_cannot_be_read_is_never_remembered() -> None:
    verifier = UnstatedVerifier()
    checker = authority(verifier)
    receipt = signed()
    assert checker.state_of(receipt) is ReceiptState.VALID
    verifier.revoked = True
    assert checker.state_of(receipt) is ReceiptState.FORGED
    assert verifier.checks == 2
    assert key_state_of(verifier, receipt.tag) is None


def test_a_fixed_hmac_key_states_one_key_state() -> None:
    assert key_state_of(HmacVerifier(KEY), "any-tag") == FIXED_KEY_STATE
    assert key_state_of(object(), "any-tag") is None


def receipt_for(dimension: str, verdict: Verdict) -> Receipt:
    unsigned = replace(signed(), dimension_id=dimension, verdict=verdict, tag="")
    return replace(unsigned, tag=hmac_tag(KEY, signed_receipt_bytes(unsigned)))


def test_a_forged_receipt_outranks_a_failure_that_sorts_first() -> None:
    checker = ReceiptAuthority(
        issuer_id="issuer",
        verifier=HmacVerifier(KEY),
        clock=lambda: START,
        qualified=frozenset({("v", "1", "core.a"), ("v", "1", "core.b")}),
        policy_version="p",
        open_runs=OpenRuns(),
    )
    forged = replace(receipt_for("core.b", Verdict.PASS), tag="0" * 64)
    receipts = [receipt_for("core.a", Verdict.FAIL), forged]
    result = ReleaseGate(checker).release(
        SUBJECT, receipts, ReleasePolicy(frozenset({"core.a", "core.b"}))
    )
    assert (result.decision, result.reason) == (ReleaseDecision.BLOCK, "forged_receipt:core.b")
