from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import pytest

from motif.agent._internal.runtime.receipts import ReceiptAuthority
from motif.agent._internal.runtime.runs.run_identity import OpenRuns
from motif.agent.app import App
from motif.agent.kernel.digest import Snapshot, snapshot_of
from motif.agent.kernel.dimensions import AssuranceRegistry
from motif.agent.kernel.evidence import EvidenceStatus
from motif.agent.kernel.operation import Operation, OperationKind
from motif.agent.kernel.policy.layers import PolicyLayer
from motif.agent.kernel.receipts import Diagnostic, Verdict, VerificationResult
from motif.agent.kernel.release import ReleaseDecision
from motif.agent.kernel.signing import HmacVerifier
from motif.agent.ports.verification import VerificationCalls
from motif.agent.sdk import Context, Runtime, SdkError, SecurityConfig, agent, verifier
from motif.agent.sdk.execution._records import ExecutionRequest
from motif.agent.sdk.execution.development import declared_registry
from motif.agent.sdk.execution.lifecycle import RunNotActive
from motif.agent.sdk.execution.limits import RuntimeLimits
from motif.agent.sdk.execution.runtime import services_of
from motif.agent.sdk.schema import schema_of
from motif.agent.sdk.security.config import SecurityConfigurationError
from motif.agent.sdk.security.signing import HmacSigner, ReceiptIssuer

GROUNDED = "quality.grounded"
KEY = b"k" * 32
START = datetime(2026, 1, 1, tzinfo=UTC)


@verifier(GROUNDED, needs_evidence=True)
def grounded(subject: Snapshot, evidence: Any) -> Verdict:
    return Verdict.PASS if evidence and subject.value in evidence[0].value else Verdict.FAIL


@verifier(GROUNDED, verifier_id="always")
def always(subject: Snapshot, evidence: Any) -> Verdict:
    return Verdict.PASS


@agent(requires=[GROUNDED])
async def quoting(ctx: Context) -> Any:
    return await ctx.release("a", ["a b"])


@agent(requires=[GROUNDED], calls_agents=[quoting])
async def forwarding(ctx: Context) -> Any:
    return await quoting(ctx)


def test_an_execution_request_keeps_the_input_it_was_made_with() -> None:
    given = {"items": [1]}
    request = ExecutionRequest("r", "a", given)
    digest = request.digest
    given["items"].append(2)
    request.input["items"].append(3)
    assert request.digest == digest
    assert request.to_dict()["input"] == {"items": [1]}


class FailingCheck:
    verifier_id = "v"
    verifier_version = "1"
    dimension_id = "core.a"

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: Any
    ) -> VerificationResult:
        return VerificationResult(Verdict.FAIL, (Diagnostic("too_short", "answer"),))


async def test_diagnostics_of_a_receipt_still_valid_stay_however_many_are_issued() -> None:
    qualified = frozenset({("v", "1", "core.a")})
    authority = ReceiptAuthority(
        issuer_id="issuer",
        verifier=HmacVerifier(KEY),
        clock=lambda: START,
        qualified=qualified,
        policy_version="p",
        open_runs=OpenRuns(),
    )
    issuer = ReceiptIssuer(
        "issuer",
        HmacSigner(KEY),
        authority,
        lambda: START,
        ttl=timedelta(minutes=5),
        policy_version="p",
        qualified=qualified,
    )
    receipts = [
        await issuer.issue(FailingCheck(), None, snapshot_of({"n": n}))  # type: ignore[arg-type]
        for n in range(1100)
    ]
    assert issuer.diagnostics[receipts[0]] == (Diagnostic("too_short", "answer"),)


@pytest.mark.parametrize("limit", ["max_outstanding_permits", "max_evidence_records"])
def test_every_runtime_limit_is_checked_when_made(limit: str) -> None:
    with pytest.raises(SdkError, match=limit):
        RuntimeLimits(**{limit: 0})


def test_static_layers_naming_an_unregistered_dimension_are_refused_as_configuration() -> None:
    with pytest.raises(SecurityConfigurationError, match=r"policy_layers: .*quality\.unknown"):
        Runtime.local(
            registry=AssuranceRegistry(),
            verifiers=[],
            policy_layers=[PolicyLayer("x", required_dimensions=frozenset({"quality.unknown"}))],
            security=SecurityConfig.development(),
        )


@dataclass(frozen=True)
class Answer:
    text: Annotated[str, "the answer in one sentence"]


def test_a_dataclass_field_description_reaches_the_schema() -> None:
    field = schema_of(Answer)["properties"]["text"]
    assert field == {"type": "string", "description": "the answer in one sentence"}


async def test_an_agent_forwarding_a_release_keeps_the_evidence_it_was_judged_with() -> None:
    runtime = Runtime.development(agents=[quoting, forwarding], verifiers=[grounded])
    async with runtime.run("r") as ctx:
        forwarded = await forwarding(ctx)
    await runtime.aclose()
    assert forwarded.decision is ReleaseDecision.RELEASE


class RecordingProvider:
    resource = "svc"
    route = (OperationKind.SERVICE_CALL, "svc", "call")

    def __init__(self) -> None:
        self.opened = 0

    def client(self, ctx: Any, **options: Any) -> Any:
        self.opened += 1
        return self

    async def adapter(self, content: bytes, operation: Operation) -> bytes:
        return content

    async def aclose(self) -> None:
        return None


async def test_no_provider_client_opens_after_the_run_ends() -> None:
    provider = RecordingProvider()
    runtime = Runtime.development(providers=[provider])
    async with runtime.run("r") as ctx:
        pass
    with pytest.raises(RunNotActive):
        services_of(runtime).providers.client(ctx, "svc")
    await runtime.aclose()
    assert provider.opened == 0


class RevokeAll:
    def is_revoked(self, tag: str) -> bool:
        return True


class AllStale:
    def status_of(self, digest: str) -> EvidenceStatus:
        return EvidenceStatus.STALE


@pytest.mark.parametrize(
    "views", [{"receipt_revocations": RevokeAll()}, {"evidence_view": AllStale()}]
)
async def test_receipt_views_in_the_security_config_reach_the_release(
    views: dict[str, Any],
) -> None:
    runtime = Runtime.local(
        registry=declared_registry((), [always]),
        verifiers=[always],
        policy_layers=[PolicyLayer("x", required_dimensions=frozenset({GROUNDED}))],
        security=replace(SecurityConfig.development(), **views),
    )
    async with runtime.run("r") as ctx:
        result = await ctx.release("a", ["a b"])
    await runtime.aclose()
    assert result.decision is not ReleaseDecision.RELEASE


def test_the_app_takes_the_release_mode_as_a_gate_mode_member() -> None:
    with pytest.raises(SdkError, match="must be a GateMode member"):
        App.development(mode="report", audit=None, banner=False)  # type: ignore[arg-type]
