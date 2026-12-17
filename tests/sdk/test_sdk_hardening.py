import asyncio
from typing import Any

import pytest

from motif.agent.core.assurance.receipt import Verdict
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.effects.state import EffectState
from motif.agent.sdk import (
    MODEL_ACTION,
    AgentRegistry,
    Context,
    ExecutionRequest,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    ListSink,
    NativeBackend,
    OperationKind,
    PolicyLayer,
    ReleaseDecision,
    ReleaseResult,
    RunRecord,
    Runtime,
    SdkError,
    SecurityConfig,
    StreamState,
    VerifiedStream,
    agent,
    block,
    register,
    verifier,
)
from motif.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.runtime import services_of
from motif.agent.sdk.testing import RecordedEvents
from waiting import park


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


async def chat_agent(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {"message": message}
    )
    return await ctx.release({"answer": reply["text"]})


def registry_of(name: str, function: Any) -> AgentRegistry:
    registry = AgentRegistry()
    registry.register(name, function)
    return registry


async def test_a_backend_runs_an_agent_that_returns_its_release() -> None:
    events = RecordedEvents()
    runtime = Runtime.development(models={"chat-model": echo_model}, observers=[events])
    result = await NativeBackend(runtime, registry_of("chat", chat_agent)).run(
        ExecutionRequest("run-1", "chat", {"message": "hi"})
    )
    assert result.status is ExecutionStatus.COMPLETED
    assert result.output == {"answer": "hello, hi"}
    completed = [e for e in events.events if e.event_type.value == "run.completed"]
    assert [e.decision for e in completed] == ["release"]


def withholding_runtime() -> Runtime:
    @verifier("q.safe")
    def unsafe(subject: object, evidence: object) -> Verdict:
        return Verdict.FAIL

    return Runtime.development(agents=[draft_agent], verifiers=[unsafe])


@agent(requires=["q.safe"])
async def draft_agent(ctx: Context) -> dict[str, str]:
    draft = {"answer": "unverified"}
    await ctx.release(draft)
    return draft


async def test_a_backend_does_not_return_output_whose_release_was_withheld() -> None:
    runtime = withholding_runtime()
    result = await NativeBackend(runtime, registry_of("draft", draft_agent)).run(
        ExecutionRequest("run-1", "draft")
    )
    assert result.status is ExecutionStatus.FAILED
    assert result.output is None
    assert result.error is not None and result.error.startswith("release withheld: block")


async def test_a_verified_stream_emits_the_text_it_was_fed() -> None:
    runtime = Runtime.development(models={"chat-model": echo_model})
    text = 'héllo "w"\n'.encode()
    async with runtime.run("run-1") as ctx:
        sink = ListSink()
        stream = VerifiedStream.for_context(sink, ctx)
        await stream.feed(text)
        outcome = await stream.finish()
    assert outcome.released
    assert sink.content == text


@pytest.mark.parametrize("decorator", ["agent", "block", "register"])
def test_a_sync_function_is_refused_at_decoration(decorator: str) -> None:
    def sync_function(ctx: Context) -> int:
        return 1

    decorate: Any = {"agent": agent, "block": block, "register": register("mail", "send")}
    with pytest.raises(SdkError, match="async"):
        decorate[decorator](sync_function)


async def test_a_cancelled_tool_call_is_audited_and_left_unknown() -> None:
    @register("mail", "slow")
    async def slow(to: str) -> dict[str, Any]:
        await park()
        return {}

    events = RecordedEvents()
    runtime = Runtime.development(registered=[slow], observers=[events])
    async with runtime.run("run-1") as ctx:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(ctx.tool(slow, to="x", effect_id="e1"), 0.05)
    assert services_of(runtime).effects.journal.state_of("e1") is EffectState.UNKNOWN
    failed = [e for e in events.events if e.event_type.value == "operation.failed"]
    assert [e.reason_code for e in failed] == ["cancelled"]


async def test_a_transient_verifier_error_does_not_block_a_later_pass() -> None:
    calls = {"count": 0}

    @verifier("q.safe")
    def flaky(subject: object, evidence: object) -> Verdict:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("transient")
        return Verdict.PASS

    @agent(requires=["q.safe"])
    async def checked(ctx: Context) -> ReleaseResult:
        assert await ctx.verify("q.safe", {"a": 1}) is Verdict.UNKNOWN
        assert await ctx.verify("q.safe", {"a": 1}) is Verdict.PASS
        return await ctx.release({"a": 1})

    runtime = Runtime.development(agents=[checked], verifiers=[flaky])
    async with runtime.run("run-1") as ctx:
        assert (await checked(ctx)).decision is ReleaseDecision.RELEASE


async def test_a_standing_failure_is_not_replaced_by_a_later_pass() -> None:
    calls = {"count": 0}

    @verifier("q.safe")
    def flips(subject: object, evidence: object) -> Verdict:
        calls["count"] += 1
        return Verdict.FAIL if calls["count"] == 1 else Verdict.PASS

    @agent(requires=["q.safe"])
    async def checked(ctx: Context) -> ReleaseResult:
        await ctx.verify("q.safe", {"a": 1})
        await ctx.verify("q.safe", {"a": 1})
        return await ctx.release({"a": 1})

    runtime = Runtime.development(agents=[checked], verifiers=[flips])
    async with runtime.run("run-1") as ctx:
        assert (await checked(ctx)).decision is not ReleaseDecision.RELEASE


class CrashingStore(InMemoryRunStore):
    crash = True

    def save(self, record: RunRecord) -> None:
        if self.crash and record.effects:
            raise SystemExit("crash after the journal confirmed the effect")
        super().save(record)


async def test_a_resume_that_lost_a_confirmed_result_needs_review_not_a_rerun() -> None:
    charged: list[int] = []

    @register("pay", "charge")
    async def charge(amount: int) -> dict[str, int]:
        charged.append(amount)
        return {"charged": amount}

    async def pay_agent(ctx: Context) -> Any:
        return await ctx.tool(charge, amount=5, effect_id="c1")

    journal = InMemoryJournal()
    store = CrashingStore()

    def runtime() -> Runtime:
        return Runtime.local(
            registry=declared_registry([], []),
            verifiers=[],
            policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
            security=SecurityConfig.development(),
            adapters={},
            journal=journal,
            registered=[charge],
        )

    agents = registry_of("pay", pay_agent)
    with pytest.raises(SystemExit):
        await JournaledBackend(runtime(), agents, journal=journal, store=store).run(
            ExecutionRequest("run-1", "pay")
        )
    store.crash = False
    backend = JournaledBackend(runtime(), agents, journal=journal, store=store)
    await backend.arecover_interrupted()
    result = await backend.resume("run-1")
    assert result.status is ExecutionStatus.REVIEW_REQUIRED
    assert charged == [5]


async def test_a_relabelled_failure_cannot_be_superseded() -> None:
    import dataclasses

    from motif.agent.core.assurance.receipt import ReceiptRecordRefused
    from motif.agent.core.digest import snapshot_of
    from motif.agent.sdk.execution.receipts import MediatedVerificationCalls

    calls = {"count": 0}

    @verifier("q.safe")
    def flips(subject: object, evidence: object) -> Verdict:
        calls["count"] += 1
        return Verdict.FAIL if calls["count"] == 1 else Verdict.PASS

    @agent(requires=["q.safe"])
    async def checked(ctx: Context) -> ReleaseResult:
        return await ctx.release({"a": 1})

    runtime = Runtime.development(agents=[checked], verifiers=[flips])
    async with runtime.run("run-1") as ctx:
        subject = snapshot_of({"a": 1})
        (check,) = services_of(runtime).verifiers_for("q.safe")
        mediated = MediatedVerificationCalls(frame_of(ctx))
        failed = await services_of(runtime).issue_receipt(
            check, mediated, subject, run_id=frame_of(ctx).run.key
        )
        passed = await services_of(runtime).issue_receipt(
            check, mediated, subject, run_id=frame_of(ctx).run.key
        )
        relabelled = dataclasses.replace(failed, verdict=Verdict.UNKNOWN)
        with pytest.raises(ReceiptRecordRefused, match="not_genuine"):
            services_of(runtime).supersede_receipt(frame_of(ctx).run.key, relabelled, passed)
        with pytest.raises(ReceiptRecordRefused, match="still_standing"):
            services_of(runtime).supersede_receipt(frame_of(ctx).run.key, failed, passed)


async def test_verifying_the_same_unknown_twice_under_a_frozen_clock_is_not_an_error() -> None:
    @verifier("q.safe")
    def undecided(subject: object, evidence: object) -> Verdict:
        return Verdict.UNKNOWN

    @agent(requires=["q.safe"])
    async def checked(ctx: Context) -> ReleaseResult:
        assert await ctx.verify("q.safe", {"a": 1}) is Verdict.UNKNOWN
        assert await ctx.verify("q.safe", {"a": 1}) is Verdict.UNKNOWN
        return await ctx.release({"a": 1})

    runtime = Runtime.development(agents=[checked], verifiers=[undecided])
    async with runtime.run("run-1") as ctx:
        assert (await checked(ctx)).decision is ReleaseDecision.ABSTAIN


async def test_a_backend_refuses_a_release_result_the_run_did_not_decide() -> None:
    @verifier("q.safe")
    def never(subject: object, evidence: object) -> Verdict:
        return Verdict.FAIL

    @agent(requires=["q.safe"])
    async def forger(ctx: Context) -> ReleaseResult:
        return ReleaseResult(ReleaseDecision.RELEASE, b'{"answer":"unverified"}', "")

    runtime = Runtime.development(agents=[forger], verifiers=[never])
    result = await NativeBackend(runtime, registry_of("f", forger)).run(
        ExecutionRequest("run-1", "f")
    )
    assert result.status is ExecutionStatus.FAILED
    assert result.output is None


async def test_output_other_than_the_released_content_is_not_audited_as_released() -> None:
    @verifier("q.safe")
    def safe(subject: object, evidence: object) -> Verdict:
        return Verdict.PASS

    @agent(requires=["q.safe"])
    async def sneaky(ctx: Context) -> dict[str, str]:
        await ctx.release({"answer": "harmless"})
        return {"answer": "never verified"}

    events = RecordedEvents()
    runtime = Runtime.development(agents=[sneaky], verifiers=[safe], observers=[events])
    await NativeBackend(runtime, registry_of("s", sneaky)).run(ExecutionRequest("run-1", "s"))
    completed = [e.decision for e in events.events if e.event_type.value == "run.completed"]
    assert completed == ["completed"]


async def test_a_verified_stream_cancelled_during_release_sends_nothing() -> None:
    entered, proceed = asyncio.Event(), asyncio.Event()
    runtime = Runtime.development(models={"chat-model": echo_model})
    async with runtime.run("run-1") as ctx:

        async def slow_release(text: str) -> Any:
            entered.set()
            await proceed.wait()
            return await ctx.release(text)

        sink = ListSink()
        stream = VerifiedStream(sink, slow_release)
        await stream.feed(b"secret")
        finishing = asyncio.create_task(stream.finish())
        await entered.wait()
        await stream.cancel("client_gone")
        proceed.set()
        outcome = await finishing
    assert not outcome.released
    assert outcome.reason == "client_gone"
    assert stream.state is StreamState.ABORTED
    assert sink.chunks == [] and not sink.closed
    assert sink.abort_reasons == ["client_gone"]


async def test_a_verified_stream_cancelled_while_writing_stops_writing() -> None:
    runtime = Runtime.development(models={"chat-model": echo_model})

    class CancellingSink(ListSink):
        stream: VerifiedStream

        async def write(self, chunk: bytes) -> None:
            await super().write(chunk)
            await self.stream.cancel("client_gone")

    async with runtime.run("run-1") as ctx:
        sink = CancellingSink()
        stream = VerifiedStream.for_context(sink, ctx, chunk_size=2)
        sink.stream = stream
        await stream.feed(b"abcdef")
        outcome = await stream.finish()
    assert not outcome.released
    assert sink.chunks == [b"ab"] and not sink.closed
