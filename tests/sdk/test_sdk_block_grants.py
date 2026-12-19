import warnings
from typing import Any

import pytest

from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.receipts import Verdict
from tystio.agent.sdk import Context, Runtime, SdkWarning
from tystio.agent.sdk.agents.decorators import VerificationFailed, block
from tystio.agent.sdk.agents.verifiers import verifier
from tystio.agent.sdk.audit.observation import ResultObservation
from tystio.agent.sdk.testing import RecordedEvents

T = AuditEventType
GRANTED = "demo.granted"


@verifier(GRANTED, verifier_id="refuses")
def refuses(subject: Any, evidence: Any) -> Verdict:
    return Verdict.FAIL


@verifier(GRANTED, verifier_id="accepts")
def accepts(subject: Any, evidence: Any) -> Verdict:
    return Verdict.PASS


@block(grants=[GRANTED])
async def granted(ctx: Context) -> dict[str, int]:
    return {"secret": 1}


class SeenResults:
    def __init__(self) -> None:
        self.values: list[Any] = []

    def observe_result(self, observation: ResultObservation) -> None:
        self.values.append(observation.value)


def development(checker: Any, events: RecordedEvents, results: SeenResults) -> Runtime:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SdkWarning)
        return Runtime.development(
            verifiers=[checker], require=[GRANTED], observers=[events], result_observers=[results]
        )


async def test_a_failed_grant_is_audited_as_a_failed_block_and_its_output_is_not_observed() -> None:
    events, results = RecordedEvents(), SeenResults()
    async with development(refuses, events, results).run("r") as ctx:
        with pytest.raises(VerificationFailed, match="grants: 'demo.granted' was fail"):
            await granted(ctx)
    types = events.types()
    assert T.BLOCK_FAILED in types
    assert T.BLOCK_COMPLETED not in types
    assert types.index(T.VERIFICATION_COMPLETED) < types.index(T.BLOCK_FAILED)
    assert results.values == []


async def test_a_passed_grant_completes_the_block_after_verification() -> None:
    events, results = RecordedEvents(), SeenResults()
    async with development(accepts, events, results).run("r") as ctx:
        assert await granted(ctx) == {"secret": 1}
    types = events.types()
    assert T.BLOCK_FAILED not in types
    assert types.index(T.VERIFICATION_COMPLETED) < types.index(T.BLOCK_COMPLETED)
    assert results.values == [{"secret": 1}]
