import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import Depends, FastAPI

from tystio.agent import App
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.integrations.fastapi import install, tystio_context
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.kernel.effects.errors import JournalUnavailable
from tystio.agent.kernel.effects.state import EffectState as S
from tystio.agent.kernel.permission import StaticDirectory, permissions_in_tenant
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.kernel.principal import PrincipalRef, TenantId
from tystio.agent.sdk import (
    Context,
    EffectIdConflict,
    PolicyLayer,
    Runtime,
    SdkError,
    SecurityConfig,
)
from tystio.agent.sdk.agents.registered import register
from tystio.agent.sdk.errors import effect_fields
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.runtime import services_of

calls: list[str] = []
fail_adapter = False


class Flaky(InMemoryJournal):
    fail_on: frozenset[S] = frozenset()

    def append(self, effect_id: str, state: S) -> None:
        if state in self.fail_on:
            raise OSError(f"journal down writing {state}")
        super().append(effect_id, state)


@register("bank", "pay", key_scope="explicit")
async def pay(ref: str) -> dict[str, str]:
    calls.append(ref)
    if fail_adapter:
        raise ConnectionResetError("reply lost after the money moved")
    return {"paid": ref}


@register("mail", "send", key_scope="run", key="ref")
async def send(ref: str) -> dict[str, str]:
    calls.append(f"mail:{ref}")
    return {"sent": ref}


@register("bank", "charge", key_scope="run", key="ref")
async def charge(ref: str) -> dict[str, str]:
    calls.append(f"charge:{ref}")
    return {"charged": ref}


def runtime_on(journal: Any) -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal,
        registered=[pay, send, charge],
    )


@pytest.fixture(autouse=True)
def reset() -> None:
    global fail_adapter
    calls.clear()
    fail_adapter = False


async def tool_call(runtime: Runtime, run_id: str, effect_id: str) -> Any:
    try:
        async with runtime.run(run_id) as ctx:
            return await ctx.tool(pay, "INV-1", effect_id=effect_id)
    except Exception as error:
        return error


async def test_n1_eviction_never_breaks_a_generation_chain() -> None:
    global fail_adapter
    journal = Flaky(max_settled=2)
    runtime = runtime_on(journal)
    journal.fail_on = frozenset({S.AUTHORIZED})
    await tool_call(runtime, "r1", "pay-1")
    journal.fail_on = frozenset()
    fail_adapter = True
    await tool_call(runtime, "r2", "pay-1")
    fail_adapter = False
    assert journal.state_of("pay-1#1") is S.UNKNOWN
    for index in range(3):
        await tool_call(runtime, f"f{index}", f"other-{index}")
    again = await tool_call(runtime, "r3", "pay-1")
    assert isinstance(again, EffectIdConflict)
    assert calls.count("INV-1") == 1 + 3


async def test_n2_explicit_ids_cannot_use_the_generation_separator() -> None:
    runtime = runtime_on(InMemoryJournal())
    refused = await tool_call(runtime, "r1", "inv#1")
    assert isinstance(refused, SdkError) and "#" in str(refused)
    assert calls == []


async def test_n2_a_successor_with_another_intent_is_not_a_generation() -> None:
    journal = InMemoryJournal()
    runtime = runtime_on(journal)
    await tool_call(runtime, "seed", "inv")
    other = journal.meta_of("inv")
    journal.begin("inv#1", type(other)(("tool_call", "other", "x"), "digest", other.recovery))  # type: ignore[arg-type]
    journal.append("inv#1", S.AUTHORIZED)
    slot = await services_of(runtime).effects.latest_slot("inv")
    assert slot.journal_id == "inv"


async def test_n3_a_request_that_reached_another_effect_is_not_retry_safe() -> None:
    journal = Flaky()
    runtime = runtime_on(journal)
    api = FastAPI()
    install(api, runtime)

    @api.post("/order")
    async def order(ctx: Context = Depends(tystio_context)) -> Any:  # noqa: B008
        await ctx.tool(charge, "o1")
        journal.fail_on = frozenset({S.AUTHORIZED})
        return await ctx.tool(send, "o1")

    transport = httpx.ASGITransport(app=api)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
        response = await http.post("/order")
    assert response.status_code == 502
    assert "retry-after" not in response.headers
    assert response.json()["retry_safe"] is False


async def test_n4_retry_and_resolve_report_certainty_from_history() -> None:
    journal = InMemoryJournal()
    runtime = runtime_on(journal)
    await tool_call(runtime, "seed", "seed")
    journal.begin("legacy", journal.meta_of("seed"))
    for state in (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN, S.AUTHORIZED, S.ABANDONED):
        journal.append("legacy", state)
    async with runtime.run("retry") as ctx:
        with pytest.raises(EffectIdConflict) as retried:
            await ctx.retry("bank", "pay", {"ref": "INV-1"}, effect_id="legacy")
    with pytest.raises(EffectIdConflict) as resolved:
        await runtime.resolve_effect("legacy", "failed", operator="ops")
    for caught in (retried, resolved):
        facts = effect_fields(caught.value)
        assert facts is not None
        assert (facts["certainty"], facts["retry_safe"]) == ("unknown", False)


async def test_n5_a_plain_close_waits_for_a_drain_in_progress(tmp_path: Path) -> None:
    entered, release = asyncio.Event(), asyncio.Event()
    app = App.development(
        audit=None,
        trace=None,
        banner=False,
        summary=False,
        journal=FileEffectJournal(tmp_path / "j"),
    )

    @app.tool(name="bank.slow", key="ref", key_scope="global")
    async def slow(ref: str) -> dict[str, str]:
        entered.set()
        await release.wait()
        return {"paid": ref}

    @app.agent
    async def run(ctx: Context) -> Any:
        return await ctx.tool(slow, "A")

    running = asyncio.create_task(app.arun(run))
    await entered.wait()
    closing = asyncio.gather(app.aclose(drain_seconds=5), app.aclose())
    await asyncio.sleep(0)
    release.set()
    outcome = await running
    await closing
    assert outcome == {"paid": "A"}
    assert FileEffectJournal(tmp_path / "j").unfinished() == ()


def test_r1_a_subclass_override_of_permissions_of_is_honoured() -> None:
    granted = frozenset({Permission("chat-model", "complete")})

    class Everyone(StaticDirectory):
        def permissions_of(self, principal: PrincipalRef) -> frozenset[Permission]:
            return granted

    held = permissions_in_tenant(Everyone({}), PrincipalRef("user", "u"), TenantId("t1"))
    assert held == granted


async def test_dx015_health_reports_an_audit_path_that_cannot_be_written(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("")
    from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink

    sink = AsyncJsonlAuditSink(blocker / "audit.jsonl")
    runtime = Runtime.development(audit=sink)
    health = await runtime.health()
    assert not health.ready
    assert "audit_path_unwritable" in health.detail
    await sink.aclose()


def test_journal_unavailable_without_facts_is_not_retry_safe() -> None:
    assert JournalUnavailable("down").retry_safe is False
