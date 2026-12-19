from dataclasses import dataclass
from typing import Annotated, Any

import pytest

from tystio.agent.kernel.dimensions import AssuranceRegistry
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.sdk import Runtime, SdkError, SecurityConfig
from tystio.agent.sdk.execution._records import ExecutionRequest
from tystio.agent.sdk.execution.lifecycle import RunNotActive
from tystio.agent.sdk.execution.limits import RuntimeLimits
from tystio.agent.sdk.execution.runtime import services_of
from tystio.agent.sdk.schema import schema_of
from tystio.agent.sdk.security.config import SecurityConfigurationError


def test_an_execution_request_keeps_the_input_it_was_made_with() -> None:
    given = {"items": [1]}
    request = ExecutionRequest("r", "a", given)
    digest = request.digest
    given["items"].append(2)
    request.input["items"].append(3)
    assert request.digest == digest
    assert request.to_dict()["input"] == {"items": [1]}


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
