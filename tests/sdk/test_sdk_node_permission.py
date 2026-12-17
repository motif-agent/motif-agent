from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from motif.agent.app import (
    Ed25519Signer,
    Ed25519Verifier,
    FileEffectJournal,
    JsonlAuditSink,
    Permission,
    PolicyBundle,
    PolicyHolder,
    PolicyLayer,
    PrincipalRef,
    StaticDirectory,
    generate_private_key,
    seal,
)
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.sdk import Context, Runtime, agent, block, register
from motif.agent.sdk.execution.development import declared_registry
from motif.agent.sdk.security.config import SecurityConfig

REFUND = Permission("payments", "refund")
SERVICE = PrincipalRef("service", "api")
ASSISTANT = PrincipalRef("agent", "assistant")
ALICE = PrincipalRef("user", "alice")
MALLORY = PrincipalRef("user", "mallory")
Node = Callable[[Context, str], Awaitable[dict[str, str]]]

ran: list[str] = []


@register("payments", "refund", key_scope="run", key="order")
async def refund_tool(order: str) -> dict[str, str]:
    ran.append(f"tool:{order}")
    return {"refunded": order}


@register("payments", "refund")
@agent
async def refund_agent(ctx: Context, order: str) -> dict[str, str]:
    ran.append(f"agent:{order}")
    return {"refunded": order}


@register("payments", "refund")
@block
async def refund_block(ctx: Context, order: str) -> dict[str, str]:
    ran.append(f"block:{order}")
    return {"refunded": order}


def principal(user: PrincipalRef, tenant: str) -> PrincipalContext:
    return PrincipalContext(user, ASSISTANT, SERVICE, tenant)


def secure_runtime(tmp_path: Path, holders: tuple[PrincipalRef, ...]) -> Runtime:
    key = generate_private_key()
    holder = PolicyHolder(Ed25519Verifier("policy", key.public_key()), minimum_version=1)
    now = datetime.now(UTC)
    layer = PolicyLayer("prod", allowed_permissions=frozenset({REFUND}))
    bundle = PolicyBundle(
        "prod", 1, now, now + timedelta(days=1), now + timedelta(days=7), (layer,)
    )
    holder.offer(seal(Ed25519Signer("policy", key), bundle))
    directory = StaticDirectory(tenants={"acme": {ref: frozenset({REFUND}) for ref in holders}})
    return Runtime.local(
        registry=declared_registry((), (), frozenset()),
        verifiers=[],
        security=SecurityConfig(policy_holder=holder, principal_directory=directory),
        require_released_returns=False,
        audit=JsonlAuditSink(tmp_path / "audit.jsonl"),
        journal=FileEffectJournal(tmp_path / "effects.journal"),
        agents=[refund_agent],
        registered=[refund_tool],
    )


async def outcome(call: Callable[[], Awaitable[Any]]) -> str:
    try:
        await call()
    except MediationDenied as denied:
        return denied.reason
    return "allowed"


@pytest.mark.parametrize("node", [refund_agent, refund_block])
async def test_a_registered_node_runs_for_a_requester_who_holds_its_permission(
    tmp_path: Path, node: Node
) -> None:
    ran.clear()
    runtime = secure_runtime(tmp_path, (ALICE, ASSISTANT, SERVICE))
    async with runtime.run("r1", principal(ALICE, "acme")) as ctx:
        assert await node(ctx, "o1") == {"refunded": "o1"}
    await runtime.aclose()
    assert len(ran) == 1


@pytest.mark.parametrize("node", [refund_agent, refund_block])
@pytest.mark.parametrize("tenant", ["acme", "other-tenant"])
async def test_a_registered_node_is_refused_like_the_tool_when_the_requester_lacks_the_permission(
    tmp_path: Path, node: Node, tenant: str
) -> None:
    ran.clear()
    runtime = secure_runtime(tmp_path, (ALICE, ASSISTANT, SERVICE))
    async with runtime.run("r1", principal(MALLORY, tenant)) as ctx:
        tool = await outcome(lambda: ctx.tool(refund_tool, order="o1"))
        with pytest.raises(MediationDenied, match="permission_denied") as denied:
            await node(ctx, "o1")
    await runtime.aclose()
    assert denied.value.reason == tool == "permission_denied"
    assert ran == []
    assert "permission:payments.refund" in (tmp_path / "audit.jsonl").read_text()


async def test_a_registered_node_is_refused_for_a_permission_holder_from_another_tenant(
    tmp_path: Path,
) -> None:
    ran.clear()
    runtime = secure_runtime(tmp_path, (ALICE, ASSISTANT, SERVICE))
    async with runtime.run("r1", principal(ALICE, "other-tenant")) as ctx:
        with pytest.raises(MediationDenied, match="permission_denied"):
            await refund_agent(ctx, "o1")
    await runtime.aclose()
    assert ran == []


@pytest.mark.parametrize("missing", [ASSISTANT, SERVICE])
async def test_a_registered_node_is_refused_when_the_actor_or_service_lacks_the_permission(
    tmp_path: Path, missing: PrincipalRef
) -> None:
    ran.clear()
    holders = tuple(ref for ref in (ALICE, ASSISTANT, SERVICE) if ref != missing)
    runtime = secure_runtime(tmp_path, holders)
    async with runtime.run("r1", principal(ALICE, "acme")) as ctx:
        with pytest.raises(MediationDenied, match="permission_denied"):
            await refund_agent(ctx, "o1")
    await runtime.aclose()
    assert ran == []


@pytest.mark.parametrize(
    ("layer", "expected"),
    [
        (PolicyLayer("dev", allowed_permissions=frozenset({REFUND})), "allowed"),
        (PolicyLayer("dev", forbidden_permissions=frozenset({REFUND})), "policy_denied"),
    ],
)
async def test_a_registered_node_follows_the_static_policy_without_a_policy_holder(
    layer: PolicyLayer, expected: str
) -> None:
    ran.clear()
    runtime = Runtime.local(
        registry=declared_registry((), (), frozenset()),
        verifiers=[],
        policy_layers=[layer],
        security=SecurityConfig.development(),
    )
    async with runtime.run("r1") as ctx:
        assert await outcome(lambda: refund_agent(ctx, "o1")) == expected
    await runtime.aclose()
    assert len(ran) == (1 if expected == "allowed" else 0)
