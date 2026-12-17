from typing import Any

import pytest

from motif.agent.core.assurance.registry import AssuranceRegistry
from motif.agent.core.audit import AuditEventType
from motif.agent.core.mediation.kernel import MediationDenied, Operation, OperationKind
from motif.agent.core.mediation.labels import (
    ClassificationLevel,
    Destination,
    LabelError,
    SecurityLabel,
)
from motif.agent.core.mediation.principal import MAX_DELEGATION_DEPTH
from motif.agent.core.policy.layers import PolicyLayer
from motif.agent.sdk import (
    MODEL_ACTION,
    Context,
    ReleaseResult,
    Runtime,
    RuntimeClosed,
    SdkError,
    agent,
)
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from motif.agent.sdk.execution.runtime import services_of
from motif.agent.sdk.security.config import SecurityConfig
from multi_agent_support import Recorded, echo, node_id


@agent
async def worker(ctx: Context, topic: str, *, times: int = 1) -> dict[str, Any]:
    await ctx.model("m", {"topic": topic})
    await ctx.release({"worker": topic})
    return {"topic": topic, "times": times, "run": ctx.run_id, "principal": ctx.principal}


@agent
async def stranger(ctx: Context) -> str:
    return "stranger"


@agent(delegates_to=[worker])
async def boss(ctx: Context, topic: str) -> Any:
    first = await ctx.delegate(worker, topic, times=2)
    second = await ctx.delegate(worker, topic)
    await ctx.release({"boss": topic})
    return first, second


@agent(delegates_to=[worker])
async def boss_of_strangers(ctx: Context) -> Any:
    return await ctx.delegate(stranger)


@agent(delegates_to=[f"{__name__}.worker"])
async def boss_by_id(ctx: Context) -> Any:
    return await ctx.delegate(worker, "by-id")


@agent
async def boss_without_declaration(ctx: Context) -> Any:
    return await ctx.delegate(worker, "x")


AGENTS: list[Any] = [
    worker,
    stranger,
    boss,
    boss_of_strangers,
    boss_by_id,
    boss_without_declaration,
]


def runtime_of(recorded: Recorded, **options: Any) -> Runtime:
    return Runtime.development(models={"m": echo}, agents=AGENTS, audit=recorded, **options)


async def test_a_delegated_agent_runs_in_its_own_run_and_its_value_comes_back() -> None:
    recorded = Recorded()
    runtime = runtime_of(recorded)
    async with runtime.run("parent") as ctx:
        first, second = await boss(ctx, "t")

    assert first["topic"] == "t" and first["times"] == 2
    assert first["run"] == "parent~worker.1"
    assert second["run"] == "parent~worker.2"
    assert first["principal"] is ctx.principal


async def test_the_child_run_records_its_parent_run() -> None:
    recorded = Recorded()
    runtime = runtime_of(recorded)
    async with runtime.run("parent") as ctx:
        await boss(ctx, "t")

    started = {e.run_id: e for e in recorded.of(AuditEventType.RUN_STARTED)}
    assert set(started) == {"parent", "parent~worker.1", "parent~worker.2"}
    assert "parent_run" not in started["parent"].attributes
    assert started["parent~worker.1"].attributes["parent_run"] == "parent"
    assert started["parent~worker.2"].attributes["parent_run"] == "parent"
    completed = {e.run_id for e in recorded.of(AuditEventType.RUN_COMPLETED)}
    assert completed == set(started)


async def test_the_parent_trace_shows_each_delegation_as_a_delegate_unit() -> None:
    recorded = Recorded()
    runtime = runtime_of(recorded)
    async with runtime.run("parent") as ctx:
        await boss(ctx, "t")

    parent_blocks = [
        e
        for e in recorded.of(AuditEventType.BLOCK_STARTED, "parent")
        if e.attributes["unit"] == "delegate"
    ]
    assert len(parent_blocks) == 2
    entry = next(
        e for e in recorded.of(AuditEventType.BLOCK_STARTED, "parent") if e.agent_id == "boss"
    )
    assert {e.parent_operation_id for e in parent_blocks} == {entry.operation_id}
    assert [e.attributes["child_run"] for e in parent_blocks] == [
        "parent~worker.1",
        "parent~worker.2",
    ]
    completed = [
        e
        for e in recorded.of(AuditEventType.BLOCK_COMPLETED, "parent")
        if e.attributes["unit"] == "delegate"
    ]
    assert {e.operation_id for e in completed} == {e.operation_id for e in parent_blocks}
    child_events = [e for e in recorded.events if e.run_id == "parent~worker.1"]
    assert child_events and all(e.run_id != "parent" for e in child_events)


async def test_a_delegated_release_does_not_touch_the_parents_release_state() -> None:
    for scope in ("agent", "union"):
        recorded = Recorded()
        runtime = runtime_of(recorded, policy_scope=scope)
        async with runtime.run(f"parent-{scope}") as ctx:
            await boss(ctx, "t")
            parent_last = ctx.last_release
        assert isinstance(parent_last, ReleaseResult)
        assert parent_last.content == b'{"boss":"t"}'
        parent_releases = recorded.of(AuditEventType.RELEASE_DECIDED, f"parent-{scope}")
        assert len(parent_releases) == 1
        completed = recorded.of(AuditEventType.RUN_COMPLETED, f"parent-{scope}")
        assert [e.decision for e in completed] == ["release"]


async def test_delegating_to_an_undeclared_agent_is_denied_and_audited() -> None:
    recorded = Recorded()
    runtime = runtime_of(recorded)
    with pytest.raises(MediationDenied) as denied:
        async with runtime.run("parent") as ctx:
            await boss_of_strangers(ctx)
    assert denied.value.reason == "delegation_not_declared"
    [event] = recorded.denials()
    assert event.reason_code == "delegation_not_declared"
    assert event.target == f"delegate:{node_id(stranger)}"
    assert {e.run_id for e in recorded.of(AuditEventType.RUN_STARTED)} == {"parent"}


async def test_an_agent_without_a_delegation_declaration_cannot_delegate() -> None:
    recorded = Recorded()
    runtime = runtime_of(recorded)
    with pytest.raises(MediationDenied, match="delegation_not_declared"):
        async with runtime.run("parent") as ctx:
            await boss_without_declaration(ctx)
    with pytest.raises(MediationDenied, match="delegation_not_declared"):
        async with runtime.run("top") as ctx:
            await ctx.delegate(worker, "x")


async def test_the_declaration_may_name_agents_by_node_id() -> None:
    runtime = runtime_of(Recorded())
    async with runtime.run("parent") as ctx:
        result = await boss_by_id(ctx)
    assert result["topic"] == "by-id"


async def test_only_agents_can_be_delegated_to() -> None:
    async def plain(ctx: Context) -> None: ...

    @agent(delegates_to=[worker])
    async def caller(ctx: Context) -> None:
        await ctx.delegate(plain)

    runtime = Runtime.development(agents=[caller, worker])
    with pytest.raises(SdkError, match=r"sdk/agents/delegation.py: delegate: .* is not decorated"):
        async with runtime.run("parent") as ctx:
            await caller(ctx)


async def test_a_failing_delegate_is_recorded_on_both_sides_and_reraised() -> None:
    @agent
    async def exploding(ctx: Context) -> None:
        raise ValueError("boom")

    @agent(delegates_to=[exploding])
    async def caller(ctx: Context) -> None:
        await ctx.delegate(exploding)

    recorded = Recorded()
    runtime = Runtime.development(agents=[caller, exploding], audit=recorded)
    with pytest.raises(ValueError, match="boom"):
        async with runtime.run("parent") as ctx:
            await caller(ctx)

    [delegate_failed] = [
        e
        for e in recorded.of(AuditEventType.BLOCK_FAILED, "parent")
        if e.attributes["unit"] == "delegate"
    ]
    assert delegate_failed.reason_code == "ValueError"
    [child_failed] = recorded.of(AuditEventType.RUN_FAILED, "parent~exploding.1")
    assert child_failed.reason_code == "ValueError"


async def test_run_ids_skip_ones_that_are_already_taken() -> None:
    runtime = runtime_of(Recorded())
    async with runtime.run("parent") as ctx:
        taken = services_of(runtime).claim_run(
            "parent~worker.1", principal=DEFAULT_PRINCIPAL, delegated=True
        )
        try:
            first = await boss_by_id(ctx)
        finally:
            services_of(runtime).unclaim_run(taken)
    assert first["run"] == "parent~worker.2"


async def test_delegating_while_the_runtime_closes_is_refused_without_trying_other_run_ids() -> (
    None
):
    runtime = runtime_of(Recorded())
    claims: list[str] = []
    claim = services_of(runtime).claim_run

    def counted(external_id: str, **options: Any) -> Any:
        claims.append(external_id)
        return claim(external_id, **options)

    services_of(runtime).claim_run = counted  # type: ignore[method-assign]
    async with runtime.run("parent") as ctx:
        services_of(runtime)._closed = True
        with pytest.raises(RuntimeClosed, match="runtime is closed"):
            await boss_by_id(ctx)
    assert claims == ["parent", "parent~worker.1"]


async def test_delegation_chains_stop_at_the_principal_depth_limit() -> None:
    levels: list[Any] = []

    def level(index: int) -> Any:
        async def run(ctx: Context) -> str:
            if index == MAX_DELEGATION_DEPTH + 1:
                return "end"
            return str(await ctx.delegate(levels[index + 1]))

        run.__name__ = run.__qualname__ = f"level_{index}"
        return agent(delegates_to=[f"{__name__}.level_{index + 1}"])(run)

    levels.extend(level(i) for i in range(MAX_DELEGATION_DEPTH + 2))
    recorded = Recorded()
    runtime = Runtime.development(agents=levels, audit=recorded)
    async with runtime.run("root") as ctx:
        with pytest.raises(MediationDenied, match="delegation_depth_exceeded"):
            await levels[0](ctx)
        assert MAX_DELEGATION_DEPTH == 4

    started = {e.run_id for e in recorded.of(AuditEventType.RUN_STARTED)}
    assert len(started) == MAX_DELEGATION_DEPTH + 1
    [denial] = recorded.denials()
    assert denial.reason_code == "delegation_depth_exceeded"


async def test_a_chain_within_the_limit_runs_to_the_end() -> None:
    levels: list[Any] = []

    def level(index: int) -> Any:
        async def run(ctx: Context) -> str:
            if index == MAX_DELEGATION_DEPTH:
                return "end"
            return str(await ctx.delegate(levels[index + 1]))

        run.__name__ = run.__qualname__ = f"short_{index}"
        return agent(delegates_to=[f"{__name__}.short_{index + 1}"])(run)

    levels.extend(level(i) for i in range(MAX_DELEGATION_DEPTH + 1))
    runtime = Runtime.development(agents=levels)
    async with runtime.run("root") as ctx:
        assert await levels[0](ctx) == "end"


async def test_a_user_run_cannot_take_a_delegated_run_id() -> None:
    runtime = runtime_of(Recorded())
    with pytest.raises(SdkError, match="reserved for delegated runs"):
        async with runtime.run("parent~worker.1"):
            pass
    async with runtime.run("parent/worker.1"):
        pass
    async with runtime.run("parent") as ctx:
        first = await boss_by_id(ctx)
    assert first["run"] == "parent~worker.1"


SECRET_ROUTE = (OperationKind.MODEL_CALL, "secret", MODEL_ACTION)
SAFE_ROUTE = (OperationKind.MODEL_CALL, "safe", MODEL_ACTION)
HR_ROUTE = (OperationKind.INVOKE, "hr-db", "read")
PUBLIC_ROUTE = (OperationKind.MODEL_CALL, "public-llm", MODEL_ACTION)


@agent
async def secret_caller(ctx: Context) -> Any:
    return await ctx.model("secret", {})


@agent(calls=[SAFE_ROUTE], delegates_to=[secret_caller])
async def narrow_boss(ctx: Context) -> Any:
    return await ctx.delegate(secret_caller)


async def test_a_delegated_agent_stays_within_the_calls_of_its_parent() -> None:
    reached: list[bytes] = []

    async def secret(content: bytes, operation: Operation) -> bytes:
        reached.append(content)
        return b"{}"

    runtime = Runtime.development(
        adapters={SECRET_ROUTE: secret, SAFE_ROUTE: secret},
        agents=[narrow_boss, secret_caller],
    )
    async with runtime.run("scoped") as ctx:
        with pytest.raises(MediationDenied, match="node_scope"):
            await narrow_boss(ctx)
    assert reached == []


@agent
async def leaker(ctx: Context, data: Any) -> Any:
    return await ctx.model("public-llm", data)


@agent
async def reader(ctx: Context) -> Any:
    return await ctx.invoke(*HR_ROUTE, {})


@agent(delegates_to=[leaker, reader])
async def label_boss(ctx: Context, direction: str) -> Any:
    if direction == "down":
        return await ctx.delegate(leaker, await ctx.invoke(*HR_ROUTE, {}))
    data = await ctx.delegate(reader)
    return await ctx.model("public-llm", data)


def labelled_runtime(sent: list[bytes]) -> Runtime:
    async def hr_db(content: bytes, operation: Operation) -> bytes:
        return b'{"salary": "confidential"}'

    async def public_llm(content: bytes, operation: Operation) -> bytes:
        sent.append(content)
        return b"{}"

    return Runtime.local(
        registry=AssuranceRegistry(),
        verifiers=[],
        policy_layers=[PolicyLayer("dev")],
        security=SecurityConfig.development(),
        adapters={HR_ROUTE: hr_db, PUBLIC_ROUTE: public_llm},
        destinations={"public-llm": Destination("public-llm", SecurityLabel())},
        source_labels={HR_ROUTE: SecurityLabel(ClassificationLevel.CONFIDENTIAL)},
        agents=[label_boss, leaker, reader],
    )


@pytest.mark.parametrize("direction", ["down", "up"])
async def test_a_label_crosses_delegation_in_both_directions(direction: str) -> None:
    sent: list[bytes] = []
    runtime = labelled_runtime(sent)
    async with runtime.run(f"labels-{direction}") as ctx:
        with pytest.raises(MediationDenied, match="label_exceeds_destination_clearance"):
            await label_boss(ctx, direction)
    assert sent == []


async def test_a_signed_label_is_read_back_only_for_its_own_value() -> None:
    sent: list[bytes] = []
    runtime = labelled_runtime(sent)
    confidential = SecurityLabel(ClassificationLevel.CONFIDENTIAL)
    async with runtime.run("signed") as ctx:
        signed = ctx.label({"salary": "x"}, confidential)
        with pytest.raises(LabelError, match="signed for a different value"):
            ctx.read_signed({"salary": "y"}, signed)
        ctx.read_signed({"salary": "x"}, signed)
        with pytest.raises(MediationDenied, match="label_exceeds_destination_clearance"):
            await ctx.model("public-llm", {"text": "anything"})
    assert sent == []
