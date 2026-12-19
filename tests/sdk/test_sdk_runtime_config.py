import dataclasses

import pytest

from tystio.agent.kernel.dimensions import AssuranceRegistry
from tystio.agent.kernel.operation import OperationKind, Rule
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.execution.assembly import assemble_runtime
from tystio.agent.sdk.execution.config import RuntimeConfig
from tystio.agent.sdk.execution.runtime import Runtime
from tystio.agent.sdk.security.config import SecurityConfig


async def echo(content: bytes, operation: object) -> bytes:
    return content


def test_the_config_keeps_its_own_copies_of_what_it_was_given() -> None:
    adapters = {(OperationKind.MODEL_CALL, "m", "complete"): echo}
    rules: list[Rule] = []
    config = RuntimeConfig(
        registry=AssuranceRegistry(), verifiers=[], adapters=adapters, rules=rules
    )
    adapters.clear()
    rules.append(lambda operation: None)
    assert config.adapters is not None and len(config.adapters) == 1
    assert config.rules == ()
    assert config.verifiers == ()
    with pytest.raises(TypeError):
        config.adapters[(OperationKind.MODEL_CALL, "n", "complete")] = echo  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        config.fidelity = "remote"  # type: ignore[misc]


def test_the_config_refuses_a_profile_that_is_not_one() -> None:
    with pytest.raises(SdkError, match=r"^sdk/execution/config.py: profile: must be a Profile"):
        RuntimeConfig(registry=AssuranceRegistry(), verifiers=(), profile="ko")  # type: ignore[arg-type]


async def test_a_runtime_is_built_from_the_parts_assembly_makes() -> None:
    config = RuntimeConfig(
        registry=AssuranceRegistry(),
        verifiers=(),
        policy_layers=[PolicyLayer("development")],
        security=SecurityConfig.development(),
    )
    runtime = Runtime(assemble_runtime(config))
    try:
        assert not runtime.closed
    finally:
        await runtime.aclose()
