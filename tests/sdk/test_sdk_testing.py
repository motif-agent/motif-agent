from typing import Any

import pytest

from tystio.agent.blocks.repository.model import ModelProvider, ModelRequest
from tystio.agent.kernel.digest import UnverifiableValue
from tystio.agent.sdk import Runtime, Snapshot, Verdict, VerificationCalls, VerificationResult
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from tystio.agent.sdk.testing import (
    GROWTH,
    LINEAR_LIMIT,
    RecordedEvents,
    running,
    size_growth,
    text_growth,
    verified,
)


class Calling:
    verifier_id = "calling"
    verifier_version = "1"
    dimension_id = "calling"

    def __init__(self, how: str) -> None:
        self.how = how

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: tuple[Snapshot, ...]
    ) -> Verdict:
        if self.how == "invoke":
            await calls.invoke("search", "query", subject.content)
        elif self.how == "lookup":
            await calls.lookup("search", "query", subject.content)
        return Verdict.PASS if len(evidence) == 1 else Verdict.UNKNOWN


class Recording:
    principal = DEFAULT_PRINCIPAL

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        self.asked.append((resource, action))

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        self.asked.append((resource, action))


async def test_running_opens_one_development_run_with_the_given_providers() -> None:
    async def complete(request: ModelRequest) -> dict[str, Any]:
        return {"text": "ok"}

    events = RecordedEvents()
    async with running(ModelProvider("model", complete), name="probe", observers=[events]) as ctx:
        assert ctx.run_id
    assert events.events


async def test_verified_wraps_a_bare_verdict_and_takes_evidence() -> None:
    assert await verified(Calling("none"), {"a": 1}, ["source"]) == VerificationResult(Verdict.PASS)
    assert await verified(Calling("none"), {"a": 1}) == VerificationResult(Verdict.UNKNOWN)


@pytest.mark.parametrize("how", ["invoke", "lookup"])
async def test_verified_fails_a_verifier_that_calls_out_without_calls(how: str) -> None:
    with pytest.raises(AssertionError, match="sdk/testing.py: calls: the verifier"):
        await verified(Calling(how), "x")


async def test_verified_hands_the_given_calls_to_the_verifier() -> None:
    calls = Recording()
    assert (await verified(Calling("invoke"), "x", calls=calls)).diagnostics == ()
    assert calls.asked == [("search", "query")]


def test_growth_stays_flat_for_constant_work_and_climbs_for_quadratic_work() -> None:
    assert text_growth(len, "a") < LINEAR_LIMIT

    def quadratic(text: str) -> int:
        return sum(1 for _ in range(len(text)) for _ in range(len(text)))

    assert text_growth(quadratic, "a", small=150) > LINEAR_LIMIT
    assert size_growth(lambda times: lambda: list(range(1000 * times))) > 1
    assert GROWTH == 8


async def test_running_closes_the_runtime_it_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[bool] = []
    real_aclose = Runtime.aclose

    async def recording_aclose(runtime: Runtime) -> None:
        closed.append(True)
        await real_aclose(runtime)

    monkeypatch.setattr(Runtime, "aclose", recording_aclose)
    async with running():
        assert closed == []
    assert closed == [True]


async def test_a_development_model_returning_nan_is_refused_as_unverifiable() -> None:
    async def nan_model(value: Any) -> Any:
        return {"score": float("nan")}

    async with running(models={"m": nan_model}) as ctx:
        with pytest.raises(UnverifiableValue, match="cannot hold exactly"):
            await ctx.model("m", {"query": "q"})
