import asyncio
import warnings
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

import pytest

from app_support import TEST_PRINCIPAL, Recorded, secure_kwargs, security_for
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.digest import canonical_json, snapshot_of
from tystio.agent.kernel.effects.state import RecoveryMode
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.kernel.principal import SignedDelegation
from tystio.agent.sdk import (
    AgentRegistry,
    AssuranceRegistry,
    Context,
    EffectState,
    ExecutionRequest,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    NativeBackend,
    Operation,
    OperationKind,
    PolicyLayer,
    PrincipalContext,
    PrincipalRef,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkWarning,
    SecurityConfig,
    Snapshot,
    Verdict,
    agent,
    block,
    register,
    verifier,
)
from tystio.agent.sdk.agents.agent_calls import UnreleasedReturn
from tystio.agent.sdk.audit.emitter import AUDIT_UNAVAILABLE
from tystio.agent.sdk.execution.backend import RunRecord, _JournaledContext
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.runtime import services_of
from tystio.agent.sdk.schema import parameters_schema, parser_of
from tystio.agent.sdk.testing import RecordedEvents

GROUNDED = "answer.grounded"
CHECKED = "x.ok"
UPDATE = (OperationKind.TOOL_CALL, "crm", "update")
DELEGATED = PrincipalContext(
    PrincipalRef("user", "u"),
    PrincipalRef("agent", "child"),
    PrincipalRef("service", "s"),
    "t",
    delegation_chain=(PrincipalRef("agent", "parent"),),
)

sent: list[str] = []


@register("mail", "send", key_scope="run", key="to")
async def send(to: str) -> dict[str, str]:
    sent.append(to)
    return {"sent": to}


@register("mail", "remind", key_scope="explicit")
async def remind(to: str) -> dict[str, str]:
    sent.append(to)
    return {"reminded": to}


async def sends(ctx: Context) -> Any:
    return await ctx.tool(send, to="a@example.com")


async def reminds(ctx: Context) -> Any:
    return await ctx.tool(remind, to="a@example.com", effect_id="welcome")


def quiet_development(**options: Any) -> Runtime:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.development(**options)


def tool_runtime(journal: InMemoryJournal, **options: Any) -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        journal=journal,
        **options,
    )


def registry_of(name: str, function: Any) -> AgentRegistry:
    agents = AgentRegistry()
    agents.register(name, function)
    return agents


def shapes(events: list[AuditEvent]) -> list[tuple[str, str | None]]:
    return [(str(event.event_type), event.reason_code) for event in events]


class FailingReleaseRecord(Recorded):
    def append(self, event: AuditEvent) -> None:
        if event.event_type is AuditEventType.RELEASE_DECIDED:
            raise OSError("disk full")
        super().append(event)


@verifier(GROUNDED)
def never_grounded(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Verdict:
    return Verdict.FAIL


async def returns_its_draft(ctx: Context) -> Any:
    draft = {"text": "unverified draft"}
    decision = await ctx.release(draft)
    assert decision.reason == AUDIT_UNAVAILABLE
    return draft


async def test_a_release_whose_record_failed_still_withholds_the_backend_output(
    tmp_path: Path,
) -> None:
    sink = FailingReleaseRecord()
    kwargs = secure_kwargs(tmp_path, required=frozenset({GROUNDED}), sink=sink)
    registry = AssuranceRegistry()
    registry.register(GROUNDED, owner="test")
    runtime = Runtime.local(
        registry=registry, verifiers=[never_grounded], security=security_for(kwargs), audit=sink
    )
    backend = NativeBackend(runtime, registry_of("a", returns_its_draft))
    result = await backend.run(ExecutionRequest("run-1", "a", {}, TEST_PRINCIPAL))
    assert result.status is ExecutionStatus.FAILED
    assert result.output is None
    assert result.error == f"release withheld: block: {AUDIT_UNAVAILABLE}"


async def test_a_release_whose_record_failed_is_the_last_release(tmp_path: Path) -> None:
    sink = FailingReleaseRecord()
    kwargs = secure_kwargs(tmp_path, sink=sink)
    runtime = Runtime.local(
        registry=AssuranceRegistry(), verifiers=[], security=security_for(kwargs), audit=sink
    )
    async with runtime.run("run-1", TEST_PRINCIPAL) as ctx:
        result = await ctx.release({"n": 1})
        assert result.reason == AUDIT_UNAVAILABLE
        assert ctx.last_release is result


async def test_a_journaled_run_keeps_the_delegation_chain_of_its_principal() -> None:
    sent.clear()
    journal = InMemoryJournal()
    runtime = tool_runtime(journal, registered=[send])
    store = InMemoryRunStore()
    backend = JournaledBackend(runtime, registry_of("a", sends), journal=journal, store=store)
    request = ExecutionRequest("run-1", "a", {}, DELEGATED)
    result = await backend.run(request)
    assert result.status is ExecutionStatus.COMPLETED
    assert sent == ["a@example.com"]
    stored = store.load("run-1")
    assert stored is not None and stored.request.principal == DELEGATED
    assert await backend.run(request) == result
    assert sent == ["a@example.com"]


def test_a_request_round_trips_signed_delegation_proofs() -> None:
    proof = SignedDelegation(
        requester=DELEGATED.requester,
        parent=PrincipalRef("agent", "parent"),
        child=DELEGATED.actor,
        tenant_id="t",
        scope=frozenset({Permission("mail", "send"), Permission("crm", "update")}),
        not_before=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=datetime(2026, 1, 2, tzinfo=UTC),
        nonce="n-1",
        issuer_id="issuer",
        tag="signed",
    )
    unscoped = replace(proof, scope=None, nonce="n-2")
    principal = PrincipalContext(
        DELEGATED.requester,
        DELEGATED.actor,
        DELEGATED.service,
        "t",
        delegation_chain=DELEGATED.delegation_chain,
        delegation_proofs=(proof, unscoped),
    )
    request = ExecutionRequest("run-1", "a", {"n": 1}, principal)
    restored = ExecutionRequest.from_dict(request.to_dict())
    assert restored == request
    assert restored.digest == request.digest


async def test_a_run_record_written_before_the_principal_change_still_loads() -> None:
    journal = InMemoryJournal()
    runtime = tool_runtime(journal, registered=[send])
    identity = services_of(runtime)._runs.allocate(services_of(runtime).clock(), "run-1")
    principal = asdict(TEST_PRINCIPAL)
    request = {"run_id": "run-1", "agent": "a", "input": {"n": 1}, "principal": principal}
    digest = snapshot_of({"agent": "a", "input": {"n": 1}, "principal": principal}).digest
    document = canonical_json(
        {
            "request": request,
            "identity": identity.to_record(),
            "request_digest": digest,
            "state": "running",
            "result": None,
            "effects": {},
        }
    )
    record = RunRecord.from_json(document)
    assert record.request.principal == TEST_PRINCIPAL
    assert record.request_digest == digest


def transient(calls: list[int]) -> Any:
    @verifier(CHECKED, verifier_id="transient")
    def check(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Verdict:
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("judge timed out")
        return Verdict.PASS

    return check


def passing(calls: list[int]) -> Any:
    @verifier(CHECKED, verifier_id="passing")
    def check(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Verdict:
        calls.append(1)
        return Verdict.PASS

    return check


@block
async def checks(ctx: Context, value: Any) -> Verdict:
    return await ctx.verify(CHECKED, value)


@block(grants=[CHECKED])
async def granted(ctx: Context) -> dict[str, int]:
    return {"a": 1}


@agent(requires=[CHECKED])
async def retries_in_a_block(ctx: Context) -> ReleaseResult:
    value = {"a": 1}
    assert await checks(ctx, value) is Verdict.UNKNOWN
    assert await checks(ctx, value) is Verdict.PASS
    return await ctx.release(value)


@agent(requires=[CHECKED])
async def releases_a_granted_value(ctx: Context) -> ReleaseResult:
    return await ctx.release(await granted(ctx))


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_an_unknown_receipt_from_a_block_is_superseded_for_the_agent(scope: str) -> None:
    calls: list[int] = []
    runtime = quiet_development(
        agents=[retries_in_a_block], verifiers=[transient(calls)], policy_scope=scope
    )
    async with runtime.run("run-1") as ctx:
        result = await retries_in_a_block(ctx)
    assert (result.decision, result.reason) == (ReleaseDecision.RELEASE, "ok")
    assert len(calls) == 2


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_a_receipt_granted_by_a_block_is_used_by_the_agents_release(scope: str) -> None:
    calls: list[int] = []
    runtime = quiet_development(
        agents=[releases_a_granted_value], verifiers=[passing(calls)], policy_scope=scope
    )
    async with runtime.run("run-1") as ctx:
        result = await releases_a_granted_value(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert len(calls) == 1


def losing_the_first_response(calls: list[bytes]) -> Any:
    async def adapter(content: bytes, operation: Operation) -> bytes:
        calls.append(content)
        if len(calls) == 1:
            raise TimeoutError("response lost")
        return b'"done"'

    return adapter


async def calls_then_retries(ctx: Context) -> Any:
    first = await ctx.call("crm", "update", {"id": 7}, effect_id="fx")
    second = await ctx.retry("crm", "update", {"id": 7}, effect_id="fx")
    return [first.state.value, second.state.value]


@pytest.mark.parametrize("journaled", [False, True])
async def test_a_retry_that_confirms_an_effect_takes_the_run_out_of_review(
    journaled: bool,
) -> None:
    calls: list[bytes] = []
    journal = InMemoryJournal()
    runtime = tool_runtime(
        journal,
        adapters={UPDATE: losing_the_first_response(calls)},
        recovery={UPDATE: RecoveryMode.IDEMPOTENT_KEY},
    )
    agents = registry_of("a", calls_then_retries)
    store = InMemoryRunStore()
    backend: Any = (
        JournaledBackend(runtime, agents, journal=journal, store=store)
        if journaled
        else NativeBackend(runtime, agents)
    )
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.COMPLETED
    assert result.output == ["unknown", "confirmed"]
    assert len(calls) == 2
    if journaled:
        stored = store.load("run-1")
        assert stored is not None
        assert stored.effects["fx"].state is EffectState.CONFIRMED
        assert stored.effects["fx"].result == b'"done"'


async def waits(ctx: Context) -> None:
    await asyncio.Event().wait()


async def test_a_cancelled_native_run_records_its_end() -> None:
    recorded = RecordedEvents()
    runtime = Runtime.development(observers=[recorded])
    backend = NativeBackend(runtime, registry_of("a", waits))
    running = asyncio.ensure_future(backend.run(ExecutionRequest("run-1", "a", {})))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert shapes(recorded.events) == [("run.started", None), ("run.failed", "cancelled")]


class Halt(BaseException): ...


async def test_a_run_left_by_a_base_exception_is_recorded_as_failed() -> None:
    recorded = RecordedEvents()
    runtime = Runtime.development(observers=[recorded])
    with pytest.raises(Halt):
        async with runtime.run("run-1"):
            raise Halt
    assert shapes(recorded.events) == [("run.started", None), ("run.failed", "Halt")]


class ClosingSink:
    def __init__(self, *, failures: int = 0) -> None:
        self.failures = failures
        self.calls = 0
        self.closed = False
        self.gate = asyncio.Event()

    def append(self, event: AuditEvent) -> None:
        return None

    async def aclose(self) -> None:
        self.calls += 1
        if self.calls <= self.failures:
            raise OSError("flush failed")
        await self.gate.wait()
        self.closed = True


async def test_a_failed_close_is_not_released_and_can_be_retried() -> None:
    sink = ClosingSink(failures=1)
    sink.gate.set()
    runtime = Runtime.development(audit=sink)
    with pytest.raises(OSError, match="flush failed"):
        await runtime.aclose()
    assert runtime.closed and not runtime.released
    await runtime.aclose()
    assert (sink.calls, sink.closed, runtime.released) == (2, True, True)
    await runtime.aclose()
    assert sink.calls == 2


async def test_a_cancelled_close_still_finishes_and_a_second_close_waits_for_it() -> None:
    sink = ClosingSink()
    runtime = Runtime.development(audit=sink)
    first = asyncio.ensure_future(runtime.aclose())
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert not runtime.released
    second = asyncio.ensure_future(runtime.aclose())
    await asyncio.sleep(0)
    assert not second.done()
    sink.gate.set()
    await second
    assert (sink.calls, sink.closed, runtime.released) == (1, True, True)


async def test_draining_from_inside_a_run_does_not_wait_for_or_cancel_that_run() -> None:
    recorded = RecordedEvents()
    runtime = Runtime.development(observers=[recorded])
    async with runtime.run("run-1"):
        await asyncio.wait_for(runtime.aclose(drain_seconds=60), timeout=5)
    current = asyncio.current_task()
    assert current is not None and current.cancelling() == 0
    assert shapes(recorded.events) == [("run.started", None), ("run.completed", None)]


@verifier(CHECKED, verifier_id="always")
def always(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Verdict:
    return Verdict.PASS


@agent(requires=[CHECKED])
async def writer(ctx: Context) -> ReleaseResult:
    return await ctx.release({"text": "hello"})


@agent
async def forwards(ctx: Context) -> ReleaseResult:
    return await writer(ctx)


@agent
async def forges(ctx: Context) -> ReleaseResult:
    await writer(ctx)
    return ReleaseResult(ReleaseDecision.RELEASE, b'{"text":"forged"}', "ok")


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_a_backend_accepts_a_childs_release_forwarded_by_its_parent(scope: str) -> None:
    runtime = quiet_development(agents=[writer, forwards], verifiers=[always], policy_scope=scope)
    backend = NativeBackend(runtime, registry_of("a", forwards))
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.COMPLETED
    assert result.output == {"text": "hello"}


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_a_backend_still_refuses_a_release_result_the_run_did_not_decide(
    scope: str,
) -> None:
    runtime = quiet_development(agents=[writer, forges], verifiers=[always], policy_scope=scope)
    backend = NativeBackend(runtime, registry_of("a", forges))
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.FAILED
    assert result.output is None
    assert result.error is not None and "did not decide in this run" in result.error


@agent(requires=[CHECKED])
async def keeps_the_first(ctx: Context) -> ReleaseResult:
    first = await ctx.release({"text": "first"})
    await ctx.release({"text": "second"})
    return first


@agent
async def returns_a_handmade_block(ctx: Context) -> ReleaseResult:
    await ctx.release({"text": "kept"})
    return ReleaseResult(ReleaseDecision.BLOCK, None, "failed:made.up")


async def test_a_backend_judges_the_returned_release_and_not_the_last_one() -> None:
    @verifier(CHECKED, verifier_id="only_first")
    def only_first(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Verdict:
        return Verdict.PASS if subject.value == {"text": "first"} else Verdict.FAIL

    runtime = quiet_development(agents=[keeps_the_first], verifiers=[only_first])
    backend = NativeBackend(runtime, registry_of("a", keeps_the_first))
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.COMPLETED
    assert result.output == {"text": "first"}


async def test_a_backend_refuses_a_withheld_result_the_run_did_not_decide() -> None:
    runtime = quiet_development(agents=[returns_a_handmade_block], verifiers=[always])
    backend = NativeBackend(runtime, registry_of("a", returns_a_handmade_block))
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.FAILED
    assert result.error is not None and "did not decide in this run" in result.error


async def priced(amount: Annotated[Decimal, "amount to charge"], plain: Decimal) -> None:
    return None


@dataclass
class Reading:
    value: float


@dataclass
class Loose:
    value: float | str


def test_a_described_decimal_parameter_is_asked_for_as_text() -> None:
    assert parameters_schema(priced)["properties"] == {
        "amount": {"type": "string", "description": "amount to charge"},
        "plain": {"type": "string"},
    }


def test_an_integer_too_large_for_a_float_is_rejected_as_a_value_error() -> None:
    with pytest.raises(ValueError, match=r"sdk/schema.py: response.value: must be a number"):
        parser_of(Reading)({"value": 10**400})
    with pytest.raises(ValueError, match="matches none of the allowed types"):
        parser_of(Loose)({"value": 10**400})
    assert parser_of(Reading)({"value": 3}) == Reading(3.0)


@agent(requires=[GROUNDED])
async def returns_a_handmade_refusal(ctx: Context) -> ReleaseResult:
    await ctx.release("unreleased text")
    return ReleaseResult(ReleaseDecision.BLOCK, None, "unreleased text")


@agent(requires=[GROUNDED])
async def returns_its_refusal(ctx: Context) -> ReleaseResult:
    return await ctx.release("unreleased text")


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_strict_returns_refuse_a_withheld_result_the_run_did_not_decide(scope: str) -> None:
    runtime = quiet_development(
        agents=[returns_a_handmade_refusal, returns_its_refusal],
        verifiers=[never_grounded],
        require_released_returns=True,
        policy_scope=scope,
    )
    with pytest.raises(UnreleasedReturn, match="a withheld ReleaseResult that this run did not"):
        async with runtime.run("run-1") as ctx:
            await returns_a_handmade_refusal(ctx)
    async with runtime.run("run-2") as ctx:
        result = await returns_its_refusal(ctx)
    assert result.decision is ReleaseDecision.BLOCK


async def test_an_explicit_effect_id_stays_run_scoped_when_run_ids_escape_alike() -> None:
    sent.clear()
    journal = InMemoryJournal()
    runtime = tool_runtime(journal, registered=[remind])
    store = InMemoryRunStore()
    backend = JournaledBackend(runtime, registry_of("a", reminds), journal=journal, store=store)
    for run_id in ("tenant:42", "tenant%3A42"):
        result = await backend.run(ExecutionRequest(run_id, "a", {}))
        assert result.status is ExecutionStatus.COMPLETED
    assert sent == ["a@example.com", "a@example.com"]
    assert set(journal._histories) == {"tenant%3A42/welcome", "tenant%253A42/welcome"}


def test_an_effect_recorded_under_the_unescaped_run_id_is_still_found() -> None:
    journal = InMemoryJournal()
    runtime = tool_runtime(journal, registered=[remind])
    request = ExecutionRequest("tenant:42", "a", {})
    identity = services_of(runtime)._runs.allocate(services_of(runtime).clock(), "tenant:42")
    context = _JournaledContext(runtime, InMemoryRunStore(), request, identity, prior={})
    assert context._journal_candidates("welcome", generated=False) == (
        "tenant:42/welcome",
        "tenant%3A42/welcome",
    )
