import warnings
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from typing import Any, cast

import pytest

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.sdk import (
    AssuranceRegistry,
    Context,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SdkError,
    SdkWarning,
    SecurityConfig,
    SecurityConfigurationError,
    Snapshot,
    Verdict,
    VerificationResult,
    agent,
    verifier,
)

type Verifiers = list[Any]
type Agents = dict[str, Callable[..., Awaitable[ReleaseResult]]]


class Recorded:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)

    def releases(self) -> list[AuditEvent]:
        return [e for e in self.events if e.event_type is AuditEventType.RELEASE_DECIDED]


def counting_verifier(dimension: str, verdict: Verdict, calls: list[str]) -> Any:
    def check(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
        calls.append(dimension)
        return VerificationResult(verdict)

    return verifier(dimension, verifier_id=dimension.replace(".", "-"))(check)


def releasing_agent(dimension: str) -> Callable[..., Awaitable[ReleaseResult]]:
    async def run(ctx: Context) -> ReleaseResult:
        return await ctx.release({"agent": dimension})

    name = "agent_" + dimension.replace(".", "_")
    run.__name__ = run.__qualname__ = name
    return cast(Callable[..., Awaitable[ReleaseResult]], agent(requires=[dimension])(run))


def build(
    dimensions: Sequence[str],
    calls: list[str],
    *,
    failing: Sequence[str] = (),
    scope: str = "agent",
    audit: Recorded | None = None,
    require: Sequence[str] = (),
) -> tuple[Runtime, Agents]:
    verifiers: Verifiers = [
        counting_verifier(d, Verdict.FAIL if d in failing else Verdict.PASS, calls)
        for d in [*require, *dimensions]
    ]
    agents: Agents = {d: releasing_agent(d) for d in dimensions}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        runtime = Runtime.development(
            agents=list(agents.values()),
            verifiers=verifiers,
            require=require,
            audit=audit,
            policy_scope=cast(Any, scope),
        )
    return runtime, agents


async def released(
    runtime: Runtime, entry: Callable[..., Awaitable[Any]], run_id: str = "run-1"
) -> Any:
    async with runtime.run(run_id) as ctx:
        return await entry(ctx)


async def test_union_scope_lets_one_agents_requirement_block_another() -> None:
    calls: list[str] = []
    runtime, agents = build(["a.ok", "b.ok"], calls, failing=["b.ok"], scope="union")
    result = await released(runtime, agents["a.ok"])
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == "failed:b.ok"


async def test_agent_scope_judges_each_agent_by_its_own_requirements() -> None:
    calls: list[str] = []
    runtime, agents = build(["a.ok", "b.ok"], calls, failing=["b.ok"])
    first = await released(runtime, agents["a.ok"], "run-1")
    second = await released(runtime, agents["b.ok"], "run-2")
    assert first.decision is ReleaseDecision.RELEASE
    assert second.decision is ReleaseDecision.BLOCK
    assert second.reason == "failed:b.ok"
    assert calls == ["a.ok", "b.ok"]


async def test_a_release_outside_any_agent_is_judged_by_every_requirement() -> None:
    calls: list[str] = []
    runtime, _ = build(["a.ok", "b.ok"], calls, failing=["b.ok"])
    async with runtime.run("run-1") as ctx:
        result = await ctx.release({"direct": True})
    assert result.decision is ReleaseDecision.BLOCK
    assert result.reason == "failed:b.ok"
    assert sorted(calls) == ["a.ok", "b.ok"]


async def test_a_nested_agent_release_uses_the_policy_of_the_agent_that_releases() -> None:
    calls: list[str] = []
    runtime, agents = build(["a.ok", "b.ok"], calls, failing=["b.ok"])
    outcomes: dict[str, ReleaseResult] = {}

    @agent(requires=["a.ok"])
    async def outer(ctx: Context) -> ReleaseResult:
        outcomes["inner"] = await agents["b.ok"](ctx)
        return await ctx.release({"outer": True})

    runtime = Runtime.development(
        agents=[outer, *agents.values()],
        verifiers=[
            counting_verifier("a.ok", Verdict.PASS, calls),
            counting_verifier("b.ok", Verdict.FAIL, calls),
        ],
        policy_scope="agent",
    )
    result = await released(runtime, outer)
    assert outcomes["inner"].decision is ReleaseDecision.BLOCK
    assert outcomes["inner"].reason == "failed:b.ok"
    assert result.decision is ReleaseDecision.RELEASE


async def test_an_agent_without_requirements_keeps_only_the_base_layers() -> None:
    calls: list[str] = []

    @agent
    async def plain(ctx: Context) -> ReleaseResult:
        return await ctx.release({"plain": True})

    runtime = Runtime.development(
        agents=[plain, releasing_agent("other.ok")],
        verifiers=[
            counting_verifier("base.ok", Verdict.PASS, calls),
            counting_verifier("other.ok", Verdict.FAIL, calls),
        ],
        require=["base.ok"],
        policy_scope="agent",
    )
    result = await released(runtime, plain)
    assert result.decision is ReleaseDecision.RELEASE
    assert calls == ["base.ok"]


async def test_verifier_calls_grow_with_the_agents_that_release_not_with_all_agents() -> None:
    dimensions = [f"d{i}.ok" for i in range(12)]
    per_agent: list[str] = []
    runtime, agents = build(dimensions, per_agent)
    async with runtime.run("run-1") as ctx:
        for entry in agents.values():
            await entry(ctx)
    union: list[str] = []
    union_runtime, union_agents = build(dimensions, union, scope="union")
    async with union_runtime.run("run-1") as ctx:
        for entry in union_agents.values():
            await entry(ctx)
    assert len(per_agent) == len(dimensions)
    assert len(union) == len(dimensions) ** 2


async def test_the_release_event_names_the_requirements_of_the_releasing_agent() -> None:
    calls: list[str] = []
    audit = Recorded()
    runtime, agents = build(["a.ok", "b.ok"], calls, audit=audit)
    await released(runtime, agents["a.ok"], "run-1")
    await released(runtime, agents["b.ok"], "run-2")
    required = [e.attributes["required_dimensions"] for e in audit.releases()]
    assert required == ["a.ok", "b.ok"]
    assert [e.agent_id for e in audit.releases()] == ["agent_a_ok", "agent_b_ok"]


def test_agent_scope_is_refused_when_a_policy_holder_defines_the_policy() -> None:
    config = replace(SecurityConfig.development(), policy_holder=cast(Any, object()))
    with pytest.raises(SecurityConfigurationError, match=r"policy_scope: 'agent' needs static"):
        Runtime.local(
            registry=AssuranceRegistry(),
            verifiers=[],
            policy_layers=[PolicyLayer("base")],
            security=config,
            policy_scope="agent",
        )


def test_an_unknown_policy_scope_is_refused() -> None:
    with pytest.raises(SdkError, match=r"policy_scope: 'both' must be one of"):
        Runtime.development(policy_scope=cast(Any, "both"))


def test_union_scope_warns_only_when_agents_declare_different_requirements() -> None:
    different = [releasing_agent("a.ok"), releasing_agent("b.ok")]
    verifiers = [
        counting_verifier("a.ok", Verdict.PASS, []),
        counting_verifier("b.ok", Verdict.PASS, []),
    ]
    with pytest.warns(SdkWarning, match=r"policy_scope: 'union'"):
        Runtime.development(agents=different, verifiers=verifiers, policy_scope="union")
    with warnings.catch_warnings():
        warnings.simplefilter("error", SdkWarning)
        Runtime.development(agents=different[:1], verifiers=verifiers[:1], policy_scope="union")
        Runtime.development(agents=different, verifiers=verifiers, policy_scope="agent")
