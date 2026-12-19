from typing import Any

import pytest

from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.sdk import (
    MODEL_ACTION,
    AgentRegistry,
    Context,
    ExecutionRequest,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    NativeBackend,
    OperationKind,
    PolicyLayer,
    Runtime,
    SecurityConfig,
    agent,
    block,
    register,
)
from tystio.agent.sdk.execution.development import (
    DEVELOPMENT_LAYER,
    declared_registry,
    development_adapters,
)

sent: list[str] = []


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": "ok"}


@register("mail", "send")
async def send_mail(to: str) -> dict[str, Any]:
    sent.append(to)
    return {"sent": True}


@block(calls=[(OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION)])
async def model_only(ctx: Context) -> Any:
    return await ctx.tool(send_mail, to="someone", effect_id="mail-1")


@agent
async def scoped_agent(ctx: Context) -> Any:
    return await model_only(ctx)


def scoped_runtime(journal: InMemoryJournal) -> Runtime:
    return Runtime.local(
        registry=declared_registry([scoped_agent], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters=development_adapters({"chat-model": echo_model}, []),
        journal=journal,
        agents=[scoped_agent],
        registered=[send_mail],
    )


def agents() -> AgentRegistry:
    registry = AgentRegistry()
    registry.register("scoped", scoped_agent)
    return registry


@pytest.fixture(autouse=True)
def no_mail_sent() -> None:
    sent.clear()


async def test_a_block_cannot_call_a_tool_outside_its_scope_in_a_run() -> None:
    runtime = scoped_runtime(InMemoryJournal())
    with pytest.raises(MediationDenied, match="node_scope"):
        async with runtime.run("run-1") as ctx:
            await scoped_agent(ctx)
    assert sent == []


async def test_the_native_backend_enforces_block_scope() -> None:
    runtime = scoped_runtime(InMemoryJournal())
    result = await NativeBackend(runtime, agents()).run(ExecutionRequest("run-1", "scoped"))
    assert result.status is ExecutionStatus.FAILED
    assert result.error == "MediationDenied: node_scope"
    assert sent == []


async def test_the_journaled_backend_enforces_block_scope() -> None:
    journal = InMemoryJournal()
    runtime = scoped_runtime(journal)
    backend = JournaledBackend(runtime, agents(), journal=journal, store=InMemoryRunStore())
    result = await backend.run(ExecutionRequest("run-1", "scoped"))
    assert result.status is ExecutionStatus.FAILED
    assert result.error == "MediationDenied: node_scope"
    assert sent == []
