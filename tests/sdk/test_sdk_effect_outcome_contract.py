import asyncio
import hashlib
import json
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app_support import MODEL_PERMISSION, TEST_PRINCIPAL, Recorded, secure_kwargs
from tystio.agent import App
from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.digest import UnverifiableValue, exact_json, snapshot_of
from tystio.agent.kernel.effects.errors import EffectRecordExists, IllegalTransition
from tystio.agent.kernel.effects.outcome import EffectOutcome
from tystio.agent.kernel.effects.state import EffectCertainty, RecoveryMode
from tystio.agent.kernel.operation import Operation
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.ports.journal import EffectMeta, journal_traits
from tystio.agent.sdk import (
    MODEL_ACTION,
    AuditWriteFailed,
    Context,
    DefinitelyNotExecuted,
    EffectError,
    EffectIdConflict,
    EffectState,
    OperationKind,
    PolicyLayer,
    Runtime,
    RuntimeClosed,
    RuntimeHealth,
    SdkError,
    SecurityConfig,
    ToolOutcomeUnconfirmed,
    effect_fields,
    register,
)
from tystio.agent.sdk.errors import recorded_certainty, retry_safe_of_error
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.runtime import services_of
from tystio.agent.sdk.execution.unaudited import EffectAuditWriteFailed, effect_unaudited

ROUTE = (OperationKind.TOOL_CALL, "crm", "update")
FIXTURES = Path(__file__).parents[1] / "project" / "fixtures" / "v0_1_1"
Adapter = Any


def local_runtime(
    adapter: Adapter,
    *,
    recovery: RecoveryMode | None = None,
    journal: Any = None,
    audit: Any = None,
) -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=replace(
            SecurityConfig.development(),
            allow_volatile_effect_journal=journal is None or not journal_traits(journal).durable,
        ),
        adapters={ROUTE: adapter},
        recovery=None if recovery is None else {ROUTE: recovery},
        journal=journal,
        audit=audit,
    )


async def lost_response(content: bytes, operation: Operation) -> bytes:
    raise TimeoutError("secret provider detail")


async def refused(content: bytes, operation: Operation) -> bytes:
    raise DefinitelyNotExecuted("secret provider detail")


async def accepted(content: bytes, operation: Operation) -> bytes:
    return b'"done"'


@pytest.mark.parametrize(
    ("state", "certainty", "retry_safe"),
    [
        (EffectState.INTENT_RECORDED, "in_progress", False),
        (EffectState.AUTHORIZED, "unknown", False),
        (EffectState.DISPATCHED, "unknown", False),
        (EffectState.ABANDONED, "unknown", False),
        (EffectState.FAILED, "failed", True),
        (EffectState.CONFIRMED, "confirmed", False),
        (EffectState.UNKNOWN, "unknown", False),
        (EffectState.HUMAN_REVIEW, "unknown", False),
        (None, "unknown", False),
        ("not-a-state", "unknown", False),
    ],
)
def test_certainty_follows_the_core_classification_and_fails_closed(
    state: Any, certainty: str, retry_safe: bool
) -> None:
    assert recorded_certainty(state) == certainty
    error = EffectIdConflict("m", effect_id="fx", state=state)
    assert (error.certainty, error.retry_safe, retry_safe_of_error(error)) == (
        certainty,
        retry_safe,
        retry_safe,
    )


class CarriesCertainty(Exception):
    def __init__(self, certainty: str, retry_safe: bool | None = None) -> None:
        super().__init__("secret detail")
        self.effect_id = "fx"
        self.state = EffectState.UNKNOWN
        self.certainty = certainty
        if retry_safe is not None:
            self.retry_safe = retry_safe


def test_a_certainty_carried_by_a_core_error_wins_over_its_state() -> None:
    assert effect_fields(CarriesCertainty("not_executed", retry_safe=True)) == {
        "effect_id": "fx",
        "state": "unknown",
        "certainty": "not_executed",
        "retry_safe": True,
    }
    assert effect_fields(CarriesCertainty("confirmed"))["retry_safe"] is False  # type: ignore[index]
    carried = EffectIdConflict(
        "m", effect_id="fx", state=EffectState.UNKNOWN, certainty=EffectCertainty.FAILED
    )
    assert (carried.certainty, carried.retry_safe) == ("failed", True)


def test_every_effect_error_exposes_the_same_attributes() -> None:
    errors: list[EffectError] = [
        EffectIdConflict("m", effect_id="fx", state=EffectState.FAILED),
        ToolOutcomeUnconfirmed("fx", EffectState.FAILED, module="m"),
    ]
    for error in errors:
        assert isinstance(error, SdkError)
        assert (error.effect_id, error.state, error.certainty, error.retry_safe) == (
            "fx",
            EffectState.FAILED,
            "failed",
            True,
        )
        assert effect_fields(error) == {
            "effect_id": "fx",
            "state": "failed",
            "certainty": "failed",
            "retry_safe": True,
        }
    unknown = ToolOutcomeUnconfirmed("fx", EffectState.UNKNOWN, module="m")
    assert (unknown.certainty, unknown.retry_safe) == ("unknown", False)
    assert effect_fields(ValueError("x")) is None


class FailsAfterTheEffect:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def append(self, event: AuditEvent) -> None:
        if self.sent:
            raise OSError("secret disk detail")


def secure_app(tmp_path: Path, sink: FailsAfterTheEffect) -> tuple[App, Any]:
    kwargs = secure_kwargs(
        tmp_path, permissions=(MODEL_PERMISSION, Permission("documents", "search"))
    )
    kwargs["audit"] = sink
    app = App.secure(**kwargs)

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        sink.sent.append(query)
        return [f"doc:{query}"]

    @app.agent
    async def chat(ctx: Context, message: str) -> list[str]:
        return await ctx.tool(search, message)

    return app, chat


async def test_an_audit_failure_after_the_effect_carries_its_id_and_state(
    tmp_path: Path,
) -> None:
    sink = FailsAfterTheEffect()
    app, chat = secure_app(tmp_path, sink)
    with pytest.raises(AuditWriteFailed) as caught:
        await app.arun(chat, principal=TEST_PRINCIPAL, message="hi")
    error = caught.value
    assert sink.sent == ["hi"]
    assert isinstance(error, EffectError)
    assert error.effect_id is not None and "documents.search" in error.effect_id
    assert error.state is EffectState.CONFIRMED
    assert (error.certainty, error.retry_safe) == ("confirmed", False)
    assert "run.failed" not in str(error)
    assert "do not retry" in str(error)
    assert "secret disk detail" not in str(error)
    assert isinstance(error.__cause__, AuditWriteFailed)


@dataclass(frozen=True)
class OutcomeWithCause:
    effect_id: str
    state: EffectState
    result: bytes | None
    cause: BaseException | None


@register("crm", "update")
async def update(name: str) -> str:
    raise ValueError("card declined: secret detail")


async def test_the_sdk_chains_the_outcome_cause_when_the_outcome_carries_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cause = ValueError("card declined: secret detail")

    async def call(self: Context, *args: Any, effect_id: str, **kwargs: Any) -> Any:
        return OutcomeWithCause(effect_id, EffectState.UNKNOWN, None, cause)

    monkeypatch.setattr(Context, "call", call)
    runtime = Runtime.development(registered=[update])
    async with runtime.run("cause") as ctx:
        with pytest.raises(ToolOutcomeUnconfirmed) as caught:
            await ctx.tool(update, "a")
    assert caught.value.__cause__ is cause
    assert "secret detail" not in str(caught.value)


async def test_a_tool_exception_is_kept_as_the_cause_end_to_end() -> None:
    runtime = Runtime.development(registered=[update])
    async with runtime.run("cause-e2e") as ctx:
        with pytest.raises(ToolOutcomeUnconfirmed) as caught:
            await ctx.tool(update, "a")
    assert isinstance(caught.value.__cause__, ValueError)
    assert caught.value.state is EffectState.UNKNOWN
    assert "secret detail" not in str(caught.value)


@register("crm", "refuse")
async def refuse(name: str) -> str:
    raise DefinitelyNotExecuted("validation failed before the provider was called")


async def test_a_tool_that_raises_definitely_not_executed_is_reported_as_not_run() -> None:
    runtime = Runtime.development(registered=[refuse])
    async with runtime.run("refused") as ctx:
        with pytest.raises(ToolOutcomeUnconfirmed) as caught:
            await ctx.tool(refuse, "a")
    assert caught.value.state is EffectState.FAILED
    assert (caught.value.certainty, caught.value.retry_safe) == ("failed", True)


async def test_retry_runs_an_unknown_idempotent_effect_again_through_mediation() -> None:
    calls: list[bytes] = []
    responses = [lost_response, accepted]

    async def adapter(content: bytes, operation: Operation) -> bytes:
        calls.append(content)
        return await responses[len(calls) - 1](content, operation)

    sink = Recorded()
    runtime = local_runtime(adapter, recovery=RecoveryMode.IDEMPOTENT_KEY, audit=sink)
    async with runtime.run("retry") as ctx:
        first = await ctx.call("crm", "update", {"id": 7}, effect_id="fx-retry")
        assert first.state is EffectState.UNKNOWN
        with pytest.raises(EffectIdConflict) as different:
            await ctx.retry("crm", "update", {"id": 8}, effect_id="fx-retry")
        assert different.value.certainty == "unknown"
        second = await ctx.retry("crm", "update", {"id": 7}, effect_id="fx-retry")
    assert second.state is EffectState.CONFIRMED
    assert len(calls) == 2
    retried = [e for e in sink.events if e.attributes.get("effect_retry") == "true"]
    assert {e.event_type for e in retried} >= {AuditEventType.OPERATION_COMPLETED}


async def test_retry_refuses_an_unknown_effect_without_an_idempotent_key() -> None:
    runtime = local_runtime(lost_response)
    async with runtime.run("no-retry") as ctx:
        await ctx.call("crm", "update", {"id": 7}, effect_id="fx-unsafe")
        with pytest.raises(EffectIdConflict) as caught:
            await ctx.retry("crm", "update", {"id": 7}, effect_id="fx-unsafe")
        with pytest.raises(SdkError, match="no record"):
            await ctx.retry("crm", "update", {"id": 7}, effect_id="fx-missing")
    assert (caught.value.effect_id, caught.value.state) == ("fx-unsafe", EffectState.UNKNOWN)
    assert "resolve_effect" in str(caught.value)


async def test_retry_runs_a_failed_effect_again() -> None:
    responses = [refused, accepted]
    calls: list[int] = []

    async def adapter(content: bytes, operation: Operation) -> bytes:
        calls.append(1)
        return await responses[len(calls) - 1](content, operation)

    runtime = local_runtime(adapter)
    async with runtime.run("failed") as ctx:
        first = await ctx.call("crm", "update", {"id": 7}, effect_id="fx-failed")
        second = await ctx.retry("crm", "update", {"id": 7}, effect_id="fx-failed")
    assert (first.state, second.state) == (EffectState.FAILED, EffectState.CONFIRMED)


async def test_an_operator_resolves_an_unknown_effect_and_the_decision_is_audited() -> None:
    sink = Recorded()
    runtime = local_runtime(lost_response, audit=sink)
    async with runtime.run("resolve") as ctx:
        await ctx.call("crm", "update", {"id": 7}, effect_id="fx-resolve")
    state = await runtime.resolve_effect("fx-resolve", "confirmed", operator="oncall-1")
    assert state is EffectState.CONFIRMED
    assert services_of(runtime).journal.state_of("fx-resolve") is EffectState.CONFIRMED
    decided = [e for e in sink.events if e.principal_id == "oncall-1"]
    assert [(e.event_type, e.decision) for e in decided] == [
        (AuditEventType.OPERATION_AUTHORIZED, "confirmed"),
        (AuditEventType.EFFECT_TRANSITIONED, "confirmed"),
    ]
    assert decided[0].attributes["effect_id"] == "fx-resolve"
    with pytest.raises(EffectIdConflict) as again:
        await runtime.resolve_effect("fx-resolve", "failed", operator="oncall-1")
    assert (again.value.state, again.value.certainty) == (EffectState.CONFIRMED, "confirmed")
    with pytest.raises(SdkError, match="outcome must be one of"):
        await runtime.resolve_effect("fx-resolve", "applied", operator="x")  # type: ignore[arg-type]


async def test_resolving_failed_lets_the_effect_be_retried() -> None:
    responses = [lost_response, accepted]
    calls: list[int] = []

    async def adapter(content: bytes, operation: Operation) -> bytes:
        calls.append(1)
        return await responses[len(calls) - 1](content, operation)

    runtime = local_runtime(adapter)
    async with runtime.run("resolve-failed") as ctx:
        await ctx.call("crm", "update", {"id": 7}, effect_id="fx-f")
        assert await runtime.resolve_effect("fx-f", "failed", operator="oncall") is (
            EffectState.FAILED
        )
        retried = await ctx.retry("crm", "update", {"id": 7}, effect_id="fx-f")
    assert retried.state is EffectState.CONFIRMED


async def test_draining_waits_for_a_run_in_flight_and_its_effect_stays_confirmed() -> None:
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(content: bytes, operation: Operation) -> bytes:
        started.set()
        await release.wait()
        return b'"done"'

    runtime = local_runtime(slow)

    async def one_run() -> EffectOutcome:
        async with runtime.run("in-flight") as ctx:
            return await ctx.call("crm", "update", {"id": 1}, effect_id="fx-drain")

    run = asyncio.create_task(one_run())
    await started.wait()
    closing = asyncio.create_task(runtime.aclose(drain_seconds=60))
    for _ in range(5):
        await asyncio.sleep(0)
    assert runtime.closed and not closing.done()
    with pytest.raises(RuntimeClosed, match="runtime is closed"):
        async with runtime.run("late"):
            pass
    release.set()
    outcome = await run
    await closing
    assert outcome.state is EffectState.CONFIRMED
    assert services_of(runtime).journal.state_of("fx-drain") is EffectState.CONFIRMED


async def test_a_run_still_in_flight_after_the_drain_is_cancelled() -> None:
    started = asyncio.Event()

    async def stuck(content: bytes, operation: Operation) -> bytes:
        started.set()
        await asyncio.Event().wait()
        return b'"never"'

    runtime = local_runtime(stuck)

    async def one_run() -> None:
        async with runtime.run("stuck") as ctx:
            await ctx.call("crm", "update", {"id": 1}, effect_id="fx-stuck")

    run = asyncio.create_task(one_run())
    await started.wait()
    await runtime.aclose(drain_seconds=0)
    assert run.done()
    with pytest.raises(asyncio.CancelledError):
        await run
    assert services_of(runtime).journal.state_of("fx-stuck") is EffectState.UNKNOWN


async def test_aclose_rejects_a_drain_that_is_not_a_finite_number() -> None:
    runtime = local_runtime(accepted)
    for bad in (-1, float("inf"), True):
        with pytest.raises(SdkError, match="drain_seconds"):
            await runtime.aclose(drain_seconds=bad)
    assert not runtime.closed


class BrokenJournal(InMemoryJournal):
    def unfinished(self) -> tuple[str, ...]:
        raise OSError("secret database detail")


async def test_health_reports_a_failing_journal_without_its_message() -> None:
    runtime = local_runtime(accepted, journal=BrokenJournal())
    health = await runtime.health()
    assert isinstance(health, RuntimeHealth)
    assert (health.journal_ok, health.ready) == (False, False)
    assert "journal_unavailable:OSError" in health.detail
    assert "secret" not in repr(health)


class QueuedSink:
    failed = True
    closed = False
    pending = 3

    def append(self, event: AuditEvent) -> None:
        return None


async def test_health_reports_runs_the_audit_queue_and_closing() -> None:
    runtime = local_runtime(accepted)
    healthy = await runtime.health()
    assert healthy == RuntimeHealth(
        closed=False, open_runs=0, journal_ok=True, audit_ok=True, audit_pending=None
    )
    assert healthy.ready
    async with runtime.run("open"):
        assert (await runtime.health()).open_runs == 1
    queued = await local_runtime(accepted, audit=QueuedSink()).health()
    assert (queued.audit_ok, queued.audit_pending, queued.ready) == (False, 3, False)
    await runtime.aclose()
    closed = await runtime.health()
    assert closed.closed and not closed.ready and "runtime_closed" in closed.detail


def test_exact_json_keeps_exact_numbers_and_refuses_lossy_ones() -> None:
    assert exact_json(b'{"a": 0.1, "b": 1.10, "c": 1e5, "d": 12345678901234567}') == {
        "a": 0.1,
        "b": 1.1,
        "c": 100000.0,
        "d": 12345678901234567,
    }
    for lossy in (b"12345678901234567.89", b"[1e400]", b'{"x": 0.10000000000000000001}'):
        with pytest.raises(UnverifiableValue, match="cannot be held exactly") as caught:
            exact_json(lossy)
        assert "12345678901234567" not in str(caught.value)
    with pytest.raises(UnverifiableValue, match=r"^kernel/digest.py: exact_json: not UTF-8 JSON"):
        exact_json(b"{not json")


def test_canonical_digests_of_existing_fixtures_are_unchanged() -> None:
    values: list[Any] = [
        json.loads(line) for line in (FIXTURES / "audit.jsonl").read_text("utf-8").splitlines()
    ]
    values += [
        {"premium": 0.1, "limit": 1.1, "n": 12345678901234567, "x": [1e-300, -0.0, 2.5e3]},
        "text",
        None,
        True,
    ]
    digests = "".join(snapshot_of(value).digest for value in values)
    assert hashlib.sha256(digests.encode()).hexdigest() == (
        "b6aadd4ac3d782ae8953da394bfd6b81adde3814915374f28717d4137486258c"
    )
    for value in values:
        content = snapshot_of(value).content
        assert snapshot_of(exact_json(content)).content == content


async def test_invoke_refuses_a_response_number_a_float_would_change() -> None:
    async def quote(content: bytes, operation: Operation) -> bytes:
        return b'{"premium": 0.1, "limit": 12345678901234567.89}'

    async def exact(content: bytes, operation: Operation) -> bytes:
        return b'{"premium": 0.1, "fee": 1.10}'

    runtime = Runtime.development(
        adapters={
            (OperationKind.MODEL_CALL, "quote", "price"): quote,
            (OperationKind.MODEL_CALL, "quote", "exact"): exact,
        }
    )
    async with runtime.run("decimal") as ctx:
        with pytest.raises(UnverifiableValue):
            await ctx.invoke(OperationKind.MODEL_CALL, "quote", "price", {"c": 1})
        out = await ctx.invoke(OperationKind.MODEL_CALL, "quote", "exact", {"c": 1})
    assert out == {"premium": 0.1, "fee": 1.1}
    assert Decimal(str(out["premium"])) == Decimal("0.1")


async def test_a_model_function_returning_a_decimal_raises_unverifiable_value() -> None:
    async def priced(value: Any) -> Any:
        return {"amount": Decimal("1.10")}

    runtime = Runtime.development(models={"pricer": priced})
    async with runtime.run("model") as ctx:
        with pytest.raises(UnverifiableValue, match="Decimal"):
            await ctx.invoke(OperationKind.MODEL_CALL, "pricer", MODEL_ACTION, {"c": 1})


async def test_an_audit_failure_inside_a_block_keeps_the_effect_facts(tmp_path: Path) -> None:
    sink = FailsAfterTheEffect()
    kwargs = secure_kwargs(
        tmp_path, permissions=(MODEL_PERMISSION, Permission("documents", "search"))
    )
    kwargs["audit"] = sink
    app = App.secure(**kwargs)

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        sink.sent.append(query)
        return [f"doc:{query}"]

    @app.block
    async def lookup(ctx: Context, message: str) -> list[str]:
        return await ctx.tool(search, message)

    @app.agent
    async def chat(ctx: Context, message: str) -> list[str]:
        return await lookup(ctx, message)

    with pytest.raises(AuditWriteFailed) as caught:
        await app.arun(chat, principal=TEST_PRINCIPAL, message="hi")
    assert isinstance(caught.value, EffectError)
    assert caught.value.certainty == "confirmed"


def test_effect_unaudited_only_replaces_failures_that_follow_an_effect_error() -> None:
    failure = AuditWriteFailed("sdk/audit/emitter.py: append: not recorded")
    kept = effect_unaudited(ToolOutcomeUnconfirmed("fx", EffectState.UNKNOWN, module="m"), failure)
    assert isinstance(kept, EffectAuditWriteFailed)
    assert (kept.effect_id, kept.state, kept.certainty) == ("fx", EffectState.UNKNOWN, "unknown")
    assert effect_unaudited(ValueError("x"), failure) is None
    assert effect_unaudited(EffectIdConflict("m"), failure) is None
    assert (
        effect_unaudited(ToolOutcomeUnconfirmed("fx", EffectState.UNKNOWN, module="m"), kept)
        is None
    )


def test_effect_fields_reads_an_unconfirmed_tool_outcome() -> None:
    error = ToolOutcomeUnconfirmed("fx", EffectState.DISPATCHED, module="m")
    assert effect_fields(error) == {
        "effect_id": "fx",
        "state": "dispatched",
        "certainty": "unknown",
        "retry_safe": False,
    }


@pytest.mark.parametrize(
    "result", [b"12345678901234567.89", b"{not json", b"\xff\xfe", b'{"a": 1, "a": 2}']
)
async def test_a_lossy_tool_result_says_the_effect_ran(
    monkeypatch: pytest.MonkeyPatch, result: bytes
) -> None:
    async def call(self: Context, *args: Any, effect_id: str, **kwargs: Any) -> Any:
        return OutcomeWithCause(effect_id, EffectState.CONFIRMED, result, None)

    monkeypatch.setattr(Context, "call", call)
    runtime = Runtime.development(registered=[update])
    async with runtime.run("lossy") as ctx:
        with pytest.raises(UnverifiableValue, match="ran \\(state confirmed\\)"):
            await ctx.tool(update, "a")


class UnsettledJournal(InMemoryJournal):
    def dispatch_settled(self, effect_id: str) -> bool:
        return False


async def test_resolve_effect_refuses_what_it_cannot_decide() -> None:
    runtime = local_runtime(lost_response, journal=UnsettledJournal())
    async with runtime.run("refusals") as ctx:
        await ctx.call("crm", "update", {"id": 7}, effect_id="fx-early")
    with pytest.raises(SdkError, match="operator must be named"):
        await runtime.resolve_effect("fx-early", "confirmed", operator="")
    with pytest.raises(SdkError, match="has no record"):
        await runtime.resolve_effect("fx-none", "confirmed", operator="oncall")
    with pytest.raises(EffectIdConflict, match="dispatch deadline") as early:
        await runtime.resolve_effect("fx-early", "failed", operator="oncall")
    assert early.value.state is EffectState.UNKNOWN
    await runtime.aclose()
    with pytest.raises(RuntimeClosed):
        await runtime.resolve_effect("fx-early", "human_review", operator="oncall")


class ClosedSink:
    closed = True
    pending = True

    def append(self, event: AuditEvent) -> None:
        return None


async def test_health_reports_a_closed_audit_sink() -> None:
    health = await local_runtime(accepted, audit=ClosedSink()).health()
    assert (health.audit_ok, health.audit_pending) == (False, None)
    assert "audit_closed" in health.detail


async def test_a_tool_conflict_uses_the_state_the_core_conflict_carries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def call(self: Context, *args: Any, effect_id: str, **kwargs: Any) -> Any:
        raise EffectRecordExists(
            effect_id,
            journal_id=f"{effect_id}#2",
            state=EffectState.CONFIRMED,
            certainty=EffectCertainty.CONFIRMED,
        )

    monkeypatch.setattr(Context, "call", call)
    runtime = Runtime.development(registered=[update])
    async with runtime.run("generations") as ctx:
        with pytest.raises(EffectIdConflict, match="already completed") as caught:
            await ctx.tool(update, "a", effect_id="fx-gen")
    assert (caught.value.state, caught.value.certainty) == (EffectState.CONFIRMED, "confirmed")
    assert isinstance(caught.value.__cause__, EffectRecordExists)


async def test_resolve_acts_on_the_latest_generation_of_an_effect() -> None:
    runtime = local_runtime(lost_response)
    journal = services_of(runtime).journal
    async with runtime.run("seed") as ctx:
        await ctx.call("crm", "update", {"id": 7}, effect_id="fx-seed")
    abandoned = "fx-abandoned"
    journal.begin(abandoned, journal.meta_of("fx-seed"))
    journal.append(abandoned, EffectState.ABANDONED)
    async with runtime.run("restart") as ctx:
        restarted = await ctx.call("crm", "update", {"id": 7}, effect_id=abandoned)
    assert restarted.state is EffectState.UNKNOWN
    assert journal.state_of(f"{abandoned}#1") is EffectState.UNKNOWN
    state = await runtime.resolve_effect(abandoned, "confirmed", operator="oncall")
    assert state is EffectState.CONFIRMED
    assert journal.state_of(f"{abandoned}#1") is EffectState.CONFIRMED
    assert journal.state_of(abandoned) is EffectState.ABANDONED


class SharedJournal(InMemoryJournal):
    process_local = False

    def dispatch_settled(self, effect_id: str) -> bool:
        return True


class ReopenedFileJournal(InMemoryJournal):
    durable = True


def journal_left_by_a_stopped_process() -> InMemoryJournal:
    journal = ReopenedFileJournal()
    meta = EffectMeta(ROUTE, snapshot_of({"id": 7}).digest, RecoveryMode.NONE)
    journal.begin("fx-crashed", meta)
    journal.append("fx-crashed", EffectState.AUTHORIZED)
    journal.append("fx-crashed", EffectState.DISPATCHED)
    return journal


async def test_health_counts_effects_a_stopped_process_left_unfinished() -> None:
    runtime = local_runtime(accepted, journal=journal_left_by_a_stopped_process())
    health = await runtime.health()
    assert health.stalled_effects == 1
    assert "effects_stalled:1" in health.detail


async def test_the_first_run_marks_a_left_dispatched_effect_unknown_so_it_can_be_resolved(
    caplog: pytest.LogCaptureFixture,
) -> None:
    journal = journal_left_by_a_stopped_process()
    runtime = local_runtime(accepted, journal=journal)
    async with runtime.run("after-restart"):
        pass
    assert journal.state_of("fx-crashed") is EffectState.UNKNOWN
    assert "left 1 effects unfinished" in caplog.text
    assert (await runtime.health()).stalled_effects == 0
    state = await runtime.resolve_effect("fx-crashed", "failed", operator="oncall")
    assert state is EffectState.FAILED


async def test_a_memory_journal_is_never_recovered_on_its_own() -> None:
    journal = InMemoryJournal()
    meta = EffectMeta(ROUTE, snapshot_of({"id": 7}).digest, RecoveryMode.NONE)
    journal.begin("fx-live", meta)
    journal.append("fx-live", EffectState.AUTHORIZED)
    runtime = local_runtime(accepted, journal=journal)
    async with runtime.run("first"):
        pass
    assert journal.state_of("fx-live") is EffectState.AUTHORIZED


async def test_an_operator_recovers_a_shared_journal_explicitly() -> None:
    journal = journal_left_by_a_stopped_process()
    shared = SharedJournal()
    meta = journal.meta_of("fx-crashed")
    shared.begin("fx-crashed", meta)
    shared.append("fx-crashed", EffectState.AUTHORIZED)
    shared.append("fx-crashed", EffectState.DISPATCHED)
    runtime = local_runtime(accepted, journal=shared)
    async with runtime.run("first"):
        pass
    assert shared.state_of("fx-crashed") is EffectState.DISPATCHED
    recovered = await runtime.recover_effects()
    assert dict(recovered) == {"fx-crashed": EffectState.UNKNOWN}
    await runtime.aclose()
    with pytest.raises(RuntimeClosed, match=r"^sdk/execution/runtime.py: recover_effects:"):
        await runtime.recover_effects()


async def test_a_resolution_the_journal_refuses_is_audited_as_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sink = Recorded()
    runtime = local_runtime(lost_response, audit=sink)
    async with runtime.run("resolve") as ctx:
        await ctx.call("crm", "update", {"id": 7}, effect_id="fx-refused")

    async def refuse(self: ManagedEffect, effect_id: str, target: EffectState) -> None:
        raise IllegalTransition("settled by another operator")

    monkeypatch.setattr(ManagedEffect, "resolve", refuse)
    with pytest.raises(EffectIdConflict, match="settled by another operator"):
        await runtime.resolve_effect("fx-refused", "failed", operator="oncall-2")
    refused = [e for e in sink.events if e.principal_id == "oncall-2"]
    assert [e.event_type for e in refused] == [
        AuditEventType.OPERATION_AUTHORIZED,
        AuditEventType.OPERATION_FAILED,
    ]
    assert refused[1].attributes["effect_id"] == "fx-refused"
