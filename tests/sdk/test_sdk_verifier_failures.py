from typing import Any

import pytest

from tystio.agent.sdk import OutputGate, Verdict


class Raising:
    verifier_id = "raising"
    verifier_version = "1"
    dimension_id = "answer.safe"

    async def verify(self, calls: Any, subject: Any, evidence: Any) -> Verdict:
        raise ConnectionError("judge unreachable")


class Untyped:
    verifier_id = "untyped"
    verifier_version = "1"
    dimension_id = "answer.safe"

    async def verify(self, calls: Any, subject: Any, evidence: Any) -> Any:
        return "pass"


@pytest.mark.parametrize("verifier", [Raising(), Untyped()])
async def test_a_verifier_that_fails_or_answers_out_of_contract_withholds_the_value(
    verifier: Any, caplog: pytest.LogCaptureFixture
) -> None:
    result = await OutputGate(verifiers=[verifier]).acheck({"answer": "hello"})
    assert not result.released
    assert result.value is None


async def test_a_raising_verifier_is_recorded_as_a_verifier_error() -> None:
    result = await OutputGate(verifiers=[Raising()]).acheck({"answer": "hello"})
    codes = {(item.code, item.target, item.detail) for item in result.diagnostics}
    assert ("verifier_error", "raising", "ConnectionError") in codes
