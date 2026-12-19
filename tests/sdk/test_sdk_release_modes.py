import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from app_support import TEST_PRINCIPAL, secure_kwargs
from tystio.agent import App
from tystio.agent._internal.runtime.receipts import ReceiptAuthority
from tystio.agent._internal.runtime.release import ReleaseGate
from tystio.agent._internal.runtime.runs.run_identity import OpenRuns
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.receipts import Receipt, SealedReceiptSet, signed_receipt_bytes
from tystio.agent.kernel.release import ReleasePolicy
from tystio.agent.kernel.signing import HmacVerifier, hmac_tag
from tystio.agent.platform.clock import wall_clock
from tystio.agent.sdk import (
    GateMode,
    OutputGate,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    Snapshot,
    Verdict,
    VerificationResult,
    verifier,
)
from tystio.agent.sdk.execution.runtime import services_of
from tystio.agent.sdk.release.verification import UNENFORCED_REASON_PREFIX

KEY = b"k" * 32
VALUE = {"answer": "x"}
OTHER = snapshot_of({"answer": "y"})
POLICY = ReleasePolicy(frozenset({"core.a", "core.b"}))
QUALIFIED = frozenset({("v", "1", "core.a"), ("v", "1", "core.b")})
Receipts = Callable[[Snapshot], list[Receipt]]
Release = Callable[[Any], ReleaseResult]


@verifier("answer.ok", verifier_id="always-pass")
def always_pass(subject: Snapshot, evidence: Any) -> VerificationResult:
    return VerificationResult(Verdict.PASS)


def receipt(subject: Snapshot, dimension: str, verdict: Verdict = Verdict.PASS) -> Receipt:
    now = wall_clock()
    unsigned = Receipt(
        subject_digest=subject.digest,
        context_digest="context",
        verifier_id="v",
        verifier_version="1",
        dimension_id=dimension,
        verdict=verdict,
        issuer_id="issuer",
        policy_version="p",
        issued_at=now,
        expires_at=now + timedelta(minutes=5),
        tag="",
    )
    return replace(unsigned, tag=hmac_tag(KEY, signed_receipt_bytes(unsigned)))


def forged(subject: Snapshot, dimension: str) -> Receipt:
    return replace(receipt(subject, dimension), tag="0" * 64)


def about_another_subject(subject: Snapshot, dimension: str) -> Receipt:
    return receipt(OTHER, dimension)


class JudgingGate:
    """Judges every candidate with the core gate over receipts made for it."""

    def __init__(self, receipts: Receipts) -> None:
        self._receipts = receipts
        self._gate = ReleaseGate(
            ReceiptAuthority(
                issuer_id="issuer",
                verifier=HmacVerifier(KEY),
                clock=wall_clock,
                qualified=QUALIFIED,
                policy_version="p",
                open_runs=OpenRuns(),
            )
        )

    def release(self, candidate: Snapshot, receipts: Any, policy: Any, **_: Any) -> ReleaseResult:
        return self._gate.release(candidate, self._receipts(candidate), POLICY)

    def release_sealed(
        self, candidate: Snapshot, sealed: SealedReceiptSet, policy: Any, **_: Any
    ) -> ReleaseResult:
        return self.release(candidate, sealed.receipts, policy)


@dataclass(frozen=True)
class Mode:
    build: Callable[[Path], tuple[Runtime, Release]]
    enforced: bool


def runtime_release(runtime: Runtime, *principal: Any) -> Release:
    async def once(value: Any) -> ReleaseResult:
        async with runtime.run("run-1", *principal) as ctx:
            return await ctx.release(value)

    return lambda value: asyncio.run(once(value))


def development(enforce: bool) -> Callable[[Path], tuple[Runtime, Release]]:
    def build(tmp_path: Path) -> tuple[Runtime, Release]:
        runtime = Runtime.development(enforce=enforce)
        return runtime, runtime_release(runtime)

    return build


def output_gate(mode: GateMode) -> Callable[[Path], tuple[Runtime, Release]]:
    def build(tmp_path: Path) -> tuple[Runtime, Release]:
        gate = OutputGate(verifiers=[always_pass], mode=mode)
        return gate.runtime, lambda value: gate.check(value).release

    return build


def secure(tmp_path: Path) -> tuple[Runtime, Release]:
    runtime = App.secure(**secure_kwargs(tmp_path)).runtime
    return runtime, runtime_release(runtime, TEST_PRINCIPAL)


MODES = {
    "development": Mode(development(enforce=True), enforced=True),
    "development_unenforced": Mode(development(enforce=False), enforced=False),
    "output_gate": Mode(output_gate(GateMode.ENFORCE), enforced=True),
    "output_gate_report": Mode(output_gate(GateMode.REPORT), enforced=False),
    "secure": Mode(secure, enforced=True),
}

INTEGRITY: dict[str, tuple[Receipts, str]] = {
    "forged": (lambda s: [forged(s, "core.a"), receipt(s, "core.b")], "forged_receipt:core.a"),
    "subject_mismatch": (
        lambda s: [about_another_subject(s, "core.a"), receipt(s, "core.b")],
        "subject_mismatch:core.a",
    ),
    "forged_beside_a_failure": (
        lambda s: [receipt(s, "core.a", Verdict.FAIL), forged(s, "core.b")],
        "forged_receipt:core.b",
    ),
    "subject_mismatch_beside_a_failure": (
        lambda s: [receipt(s, "core.a", Verdict.FAIL), about_another_subject(s, "core.b")],
        "subject_mismatch:core.b",
    ),
}

SHORTFALL: dict[str, tuple[Receipts, ReleaseDecision, str]] = {
    "failed": (
        lambda s: [receipt(s, "core.a", Verdict.FAIL), receipt(s, "core.b")],
        ReleaseDecision.BLOCK,
        "failed:core.a",
    ),
    "unknown": (
        lambda s: [receipt(s, "core.a", Verdict.UNKNOWN), receipt(s, "core.b")],
        ReleaseDecision.ABSTAIN,
        "unknown:core.a",
    ),
    "missing_receipt": (
        lambda s: [receipt(s, "core.b")],
        ReleaseDecision.ABSTAIN,
        "missing_receipt:core.a",
    ),
}


def releasing(
    mode: Mode, receipts: Receipts, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> ReleaseResult:
    runtime, release = mode.build(tmp_path)
    assert services_of(runtime).release_enforced is mode.enforced
    monkeypatch.setattr(services_of(runtime), "gate", JudgingGate(receipts))
    return release(VALUE)


@pytest.mark.parametrize("mode", MODES.values(), ids=MODES.keys())
@pytest.mark.parametrize("case", INTEGRITY.values(), ids=INTEGRITY.keys())
def test_an_integrity_failure_is_never_released_in_any_mode(
    mode: Mode, case: tuple[Receipts, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    receipts, reason = case
    result = releasing(mode, receipts, tmp_path, monkeypatch)
    assert (result.decision, result.reason) == (ReleaseDecision.BLOCK, reason)
    assert (result.content, result.unenforced) == (None, None)


@pytest.mark.parametrize("mode", MODES.values(), ids=MODES.keys())
@pytest.mark.parametrize("case", SHORTFALL.values(), ids=SHORTFALL.keys())
def test_a_shortfall_is_released_only_when_release_is_unenforced(
    mode: Mode,
    case: tuple[Receipts, ReleaseDecision, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    receipts, decision, reason = case
    result = releasing(mode, receipts, tmp_path, monkeypatch)
    if mode.enforced:
        assert (result.decision, result.reason) == (decision, reason)
        assert (result.content, result.unenforced) == (None, None)
        return
    assert (result.decision, result.unenforced) == (ReleaseDecision.RELEASE, decision)
    assert result.reason == UNENFORCED_REASON_PREFIX + reason
    assert result.content == snapshot_of(VALUE).content
