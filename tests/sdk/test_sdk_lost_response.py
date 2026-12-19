from dataclasses import replace

import pytest

from tystio.agent.kernel.effects.state import RecoveryMode
from tystio.agent.kernel.operation import Operation
from tystio.agent.sdk import (
    EffectIdConflict,
    EffectRecordExists,
    EffectState,
    OperationKind,
    PolicyLayer,
    Runtime,
    SecurityConfig,
)
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry

ROUTE = (OperationKind.TOOL_CALL, "payment", "charge")
CHARGE = {"payment_id": "P-7", "amount": 1200}


class Provider:
    def __init__(self, *, deduplicates: bool) -> None:
        self.deduplicates = deduplicates
        self.requests = 0
        self.charges: list[str] = []

    async def charge(self, key: str) -> bytes:
        self.requests += 1
        if not (self.deduplicates and key in self.charges):
            self.charges.append(key)
        if self.requests == 1:
            raise TimeoutError("the charge was applied, then the response was lost")
        return b'{"status":"charged"}'

    async def adapter(self, content: bytes, operation: Operation) -> bytes:
        return await self.charge(operation.effect_id)


async def naive_retry(provider: Provider, key: str, attempts: int) -> bytes | None:
    for _ in range(attempts):
        try:
            return await provider.charge(key)
        except TimeoutError:
            continue
    return None


def runtime_for(provider: Provider, recovery: RecoveryMode) -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=replace(SecurityConfig.development(), allow_volatile_effect_journal=True),
        adapters={ROUTE: provider.adapter},
        recovery={ROUTE: recovery},
    )


async def test_a_naive_retry_charges_twice_where_a_stable_effect_id_charges_once() -> None:
    naive = Provider(deduplicates=False)
    await naive_retry(naive, "P-7", attempts=2)
    managed = Provider(deduplicates=False)
    runtime = runtime_for(managed, RecoveryMode.NONE)
    async with runtime.run("pay") as ctx:
        first = await ctx.call("payment", "charge", CHARGE, effect_id="P-7")
        with pytest.raises(EffectRecordExists):
            await ctx.call("payment", "charge", CHARGE, effect_id="P-7")
    await runtime.aclose()
    assert naive.charges == ["P-7", "P-7"]
    assert first.state is EffectState.UNKNOWN
    assert (managed.requests, managed.charges) == (1, ["P-7"])


async def test_without_a_recovery_contract_an_unknown_charge_waits_for_an_operator() -> None:
    provider = Provider(deduplicates=False)
    runtime = runtime_for(provider, RecoveryMode.NONE)
    async with runtime.run("pay") as ctx:
        await ctx.call("payment", "charge", CHARGE, effect_id="P-7")
        with pytest.raises(EffectIdConflict) as refused:
            await ctx.retry("payment", "charge", CHARGE, effect_id="P-7")
    assert provider.charges == ["P-7"]
    resolved = await runtime.resolve_effect("P-7", "confirmed", operator="operator-1")
    await runtime.aclose()
    assert refused.value.state is EffectState.UNKNOWN
    assert resolved is EffectState.CONFIRMED
    assert provider.requests == 1


async def test_an_idempotent_key_retry_charges_once_only_when_the_provider_deduplicates() -> None:
    charged: dict[bool, list[str]] = {}
    for deduplicates in (True, False):
        provider = Provider(deduplicates=deduplicates)
        runtime = runtime_for(provider, RecoveryMode.IDEMPOTENT_KEY)
        async with runtime.run("pay") as ctx:
            first = await ctx.call("payment", "charge", CHARGE, effect_id="P-7")
            second = await ctx.retry("payment", "charge", CHARGE, effect_id="P-7")
        await runtime.aclose()
        assert (first.state, second.state) == (EffectState.UNKNOWN, EffectState.CONFIRMED)
        assert provider.requests == 2
        charged[deduplicates] = provider.charges
    assert charged == {True: ["P-7"], False: ["P-7", "P-7"]}
