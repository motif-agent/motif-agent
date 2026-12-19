from typing import Any

import pytest

from tystio.agent import App
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.effects.errors import IllegalTransition
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.sdk import (
    AgentRegistry,
    Context,
    EffectIdConflict,
    ExecutionRequest,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    PolicyLayer,
    Runtime,
    SecurityConfig,
    register,
)
from tystio.agent.sdk.agents.tool_keys import key_digest
from tystio.agent.sdk.execution.backend import RunRecord, RunState
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry
from tystio.agent.sdk.execution.runtime import services_of

S = EffectState
charges: list[str] = []
notes: list[str] = []


class Flaky(InMemoryJournal):
    def __init__(self) -> None:
        super().__init__()
        self.fail_on: set[EffectState] = set()

    def append(self, effect_id: str, state: EffectState) -> None:
        if state in self.fail_on:
            raise OSError(f"journal down writing {state.value}")
        super().append(effect_id, state)


class FlakyStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.fail_effects = False

    def save(self, record: RunRecord) -> None:
        if self.fail_effects and record.effects and record.state is RunState.RUNNING:
            raise OSError("run store down")
        super().save(record)


@register("bank", "charge", key="ref", key_scope="global", recovery=RecoveryMode.IDEMPOTENT_KEY)
async def charge(ref: str) -> dict[str, str]:
    charges.append(ref)
    return {"charged": ref}


@register("bank", "note", key_scope="explicit")
async def note(text: str) -> dict[str, str]:
    notes.append(text)
    return {"noted": text}


async def pay_agent(ctx: Context, ref: str) -> Any:
    return await ctx.tool(charge, ref)


async def note_agent(ctx: Context) -> Any:
    return await ctx.tool(note, "hello", effect_id="order-42")


CHARGE_ID = f"g:bank.charge:{key_digest('INV-9')}"


def build(
    journal: InMemoryJournal, store: InMemoryRunStore | None = None
) -> tuple[Runtime, JournaledBackend]:
    runtime = Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal,
        registered=[charge, note],
    )
    agents = AgentRegistry()
    agents.register("pay", pay_agent)
    agents.register("note", note_agent)
    backend = JournaledBackend(runtime, agents, journal=journal, store=store or InMemoryRunStore())
    return runtime, backend


@pytest.fixture(autouse=True)
def _reset() -> None:
    charges.clear()
    notes.clear()


async def test_dx001_backend_never_reruns_a_doubtful_charge_under_a_new_key() -> None:
    journal = Flaky()
    runtime, backend = build(journal)
    journal.fail_on = {S.CONFIRMED}
    first = await backend.run(ExecutionRequest("run-1", "pay", {"ref": "INV-9"}))
    assert first.status is ExecutionStatus.REVIEW_REQUIRED
    journal.fail_on = set()
    assert await services_of(runtime).effects.arecover() == {CHARGE_ID: S.UNKNOWN}
    journal.fail_on = {S.DISPATCHED}
    second = await backend.run(ExecutionRequest("run-2", "pay", {"ref": "INV-9"}))
    journal.fail_on = set()
    assert second.status is ExecutionStatus.REVIEW_REQUIRED
    await services_of(runtime).effects.arecover()
    assert charges == ["INV-9"]
    assert journal.state_of(CHARGE_ID) in (S.UNKNOWN, S.HUMAN_REVIEW)
    assert S.ABANDONED not in journal.history(CHARGE_ID)
    await backend.run(ExecutionRequest("run-3", "pay", {"ref": "INV-9"}))
    assert journal.state_of(f"{CHARGE_ID}#1") is None, "no new generation, no new key"
    assert all(effect_id == CHARGE_ID for effect_id in journal._histories)


async def test_dx023_a_run_store_failure_after_a_confirmed_effect_is_not_failed() -> None:
    journal = InMemoryJournal()
    store = FlakyStore()
    _, backend = build(journal, store)
    store.fail_effects = True
    result = await backend.run(ExecutionRequest("run-1", "pay", {"ref": "INV-9"}))
    store.fail_effects = False
    assert charges == ["INV-9"]
    assert journal.state_of(CHARGE_ID) is S.CONFIRMED
    assert result.status is ExecutionStatus.REVIEW_REQUIRED
    assert CHARGE_ID in (result.error or "")
    again = await backend.run(ExecutionRequest("run-1", "pay", {"ref": "INV-9"}))
    assert again.status is ExecutionStatus.REVIEW_REQUIRED
    assert charges == ["INV-9"]


async def test_dx021_an_explicit_effect_id_is_run_scoped_in_the_backend() -> None:
    journal = InMemoryJournal()
    _, backend = build(journal)
    for run_id in ("n-1", "n-2"):
        result = await backend.run(ExecutionRequest(run_id, "note"))
        assert result.status is ExecutionStatus.COMPLETED
    assert set(journal._histories) == {"n-1/order-42", "n-2/order-42"}
    assert notes == ["hello", "hello"]


async def test_dx021_an_explicit_effect_id_is_journal_global_in_runtime_run() -> None:
    journal = InMemoryJournal()
    runtime, _ = build(journal)
    async with runtime.run("m-1") as ctx:
        await note_agent(ctx)
    with pytest.raises(EffectIdConflict) as conflict:
        async with runtime.run("m-2") as ctx:
            await note_agent(ctx)
    assert conflict.value.state is S.CONFIRMED
    assert notes == ["hello"]


@pytest.mark.parametrize("failing", [S.AUTHORIZED, S.DISPATCHED])
async def test_dx005_app_path_retries_a_call_whose_journal_failed_before_dispatch(
    failing: EffectState,
) -> None:
    journal = Flaky()
    app = App.development(banner=False, summary=False, audit=None, trace=False, journal=journal)
    paid: list[str] = []

    @app.tool(name="bank.pay", key="ref", key_scope="global")
    async def pay(ref: str) -> dict[str, str]:
        paid.append(ref)
        return {"paid": ref}

    @app.agent
    async def agent(ctx: Context, ref: str) -> Any:
        return await ctx.tool(pay, ref)

    journal.fail_on = {failing}
    with pytest.raises(Exception, match="journal down"):
        await app.arun(agent, ref="r2")
    journal.fail_on = set()
    assert paid == []
    assert await app.arun(agent, ref="r2") == {"paid": "r2"}
    assert paid == ["r2"]
    with pytest.raises(IllegalTransition, match="confirmed") as again:
        await app.arun(agent, ref="r2")
    assert "did not execute" not in str(again.value)
    assert paid == ["r2"]
