import asyncio
import itertools
import warnings
from collections.abc import Callable, Sequence
from typing import Any, cast

import pytest

from multi_agent_support import counting
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.kernel.release import ReleaseDecision, ReleaseResult
from tystio.agent.sdk import (
    AgentRegistry,
    Context,
    ExecutionRequest,
    ExecutionStatus,
    NativeBackend,
    Runtime,
    SdkError,
    SdkWarning,
    SecurityConfig,
    Verdict,
    agent,
)
from tystio.agent.sdk.execution.development import declared_registry
from tystio.agent.sdk.execution.frame import frame_of
from tystio.agent.sdk.execution.limits import RuntimeLimits
from tystio.agent.sdk.execution.scopes import (
    DEFAULT_MAX_RELEASE_RECORDS,
    ReleaseHistoryFull,
    ReleaseLedger,
)
from tystio.agent.sdk.testing import GROWTH, LINEAR_LIMIT, size_growth

PAST_THE_OLD_LIMIT = 1025


def runtime_of(
    agents: Sequence[Any],
    *,
    scope: str = "agent",
    verdict: Verdict = Verdict.PASS,
    limits: RuntimeLimits | None = None,
) -> Runtime:
    verifiers = [counting("safe.ok", [], verdict)]
    options: dict[str, Any] = {} if limits is None else {"limits": limits}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.local(
            registry=declared_registry(agents, verifiers),
            verifiers=verifiers,
            policy_layers=[PolicyLayer("development")],
            security=SecurityConfig.development(),
            agents=agents,
            policy_scope=cast(Any, scope),
            require_released_returns=True,
            **options,
        )


def withheld(reason: str) -> ReleaseResult:
    return ReleaseResult(ReleaseDecision.BLOCK, None, reason)


def test_a_ledger_keeps_every_distinct_release_it_was_given() -> None:
    ledger = ReleaseLedger()
    for number in range(PAST_THE_OLD_LIMIT):
        ledger.record_released(f"digest-{number}")
    assert ledger.has_released("digest-0")
    assert ledger.has_released(f"digest-{PAST_THE_OLD_LIMIT - 1}")
    assert not ledger.has_released("digest-other")
    assert len(ledger) == PAST_THE_OLD_LIMIT


def test_a_repeated_release_holds_nothing_new() -> None:
    ledger = ReleaseLedger()
    first = ledger.record_withheld(withheld("blocked"))
    for _ in range(10_000):
        ledger.record_released("same")
        assert ledger.record_withheld(withheld("blocked")) is first
    assert len(ledger) == 2


def test_a_withheld_result_matches_only_the_object_the_ledger_returned() -> None:
    ledger = ReleaseLedger()
    held = ledger.record_withheld(withheld("blocked"))
    assert ledger.has_withheld(held)
    assert not ledger.has_withheld(ReleaseResult(ReleaseDecision.BLOCK, None, "blocked"))
    assert not ledger.has_withheld(withheld("other"))


def test_a_full_ledger_refuses_another_release_instead_of_forgetting_one() -> None:
    ledger = ReleaseLedger(2)
    ledger.record_released("a")
    ledger.require_room("run")
    ledger.record_withheld(withheld("b"))
    with pytest.raises(ReleaseHistoryFull, match="already decided 2 distinct results"):
        ledger.require_room("run")
    assert ledger.has_released("a")
    assert issubclass(ReleaseHistoryFull, SdkError)


def test_the_limit_is_a_runtime_limit() -> None:
    assert RuntimeLimits().max_release_records == DEFAULT_MAX_RELEASE_RECORDS
    with pytest.raises(SdkError, match="max_release_records"):
        RuntimeLimits(max_release_records=0)


@agent(requires=["safe.ok"])
async def releases_many(ctx: Context, count: int = PAST_THE_OLD_LIMIT) -> ReleaseResult:
    first = await ctx.release({"n": 0})
    for number in range(1, count):
        await ctx.release({"n": number})
    return first


@agent
async def calls_releases_many(ctx: Context) -> ReleaseResult:
    return await releases_many(ctx)


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_an_agent_may_return_its_first_release_after_many_others(scope: str) -> None:
    runtime = runtime_of([releases_many, calls_releases_many], scope=scope)
    async with runtime.run("run-1") as ctx:
        result = await calls_releases_many(ctx)
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {"n": 0}


def test_releasing_many_results_takes_time_in_proportion_to_their_number() -> None:
    each = 400 // GROWTH

    def prepare(times: int) -> Callable[[], object]:
        runtime = runtime_of([releases_many])
        run_ids = itertools.count()

        async def release_all() -> None:
            async with runtime.run(f"run-{next(run_ids)}") as ctx:
                await releases_many(ctx, each * times)

        return lambda: asyncio.run(release_all())

    assert size_growth(prepare) < LINEAR_LIMIT


@pytest.mark.parametrize("scope", ["agent", "union"])
async def test_an_agent_may_return_its_first_withheld_result_after_many_others(
    scope: str,
) -> None:
    runtime = runtime_of([releases_many, calls_releases_many], scope=scope, verdict=Verdict.FAIL)
    async with runtime.run("run-1") as ctx:
        result = await calls_releases_many(ctx)
    assert result.decision is not ReleaseDecision.RELEASE
    assert result.content is None


@agent(requires=["safe.ok"])
async def repeats(ctx: Context) -> ReleaseResult:
    for _ in range(999):
        await ctx.release({"n": 0})
    return await ctx.release({"n": 0})


async def test_repeating_one_release_does_not_grow_the_history() -> None:
    runtime = runtime_of([repeats])
    async with runtime.run("run-1") as ctx:
        await repeats(ctx)
        assert len(frame_of(ctx).run.releases) == 1


async def test_a_run_past_its_release_limit_fails_loudly() -> None:
    runtime = runtime_of([releases_many], limits=RuntimeLimits(max_release_records=3))
    async with runtime.run("run-1") as ctx:
        with pytest.raises(ReleaseHistoryFull):
            await releases_many(ctx, count=4)
        assert len(frame_of(ctx).run.releases) == 3


def registry_of(function: Any) -> AgentRegistry:
    agents = AgentRegistry()
    agents.register("a", function)
    return agents


async def test_a_backend_accepts_a_release_decided_long_before_the_last_one() -> None:
    runtime = runtime_of([releases_many], scope="union")
    backend = NativeBackend(runtime, registry_of(releases_many))
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.COMPLETED
    assert result.output == {"n": 0}


@agent(requires=["safe.ok"])
async def returns_an_earlier_withheld(ctx: Context) -> ReleaseResult:
    first = await ctx.release({"n": 0})
    await ctx.release({"n": 1})
    return first


async def test_a_backend_reports_an_earlier_withheld_result_as_withheld_not_foreign() -> None:
    runtime = runtime_of([returns_an_earlier_withheld], scope="union", verdict=Verdict.FAIL)
    backend = NativeBackend(runtime, registry_of(returns_an_earlier_withheld))
    result = await backend.run(ExecutionRequest("run-1", "a", {}))
    assert result.status is ExecutionStatus.FAILED
    assert result.output is None
    assert result.error is not None and result.error.startswith("release withheld")
