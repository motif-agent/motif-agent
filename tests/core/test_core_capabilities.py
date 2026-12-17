from collections.abc import Sequence
from typing import Any

import pytest

from motif.agent.core.assurance.receipt import (
    VerificationMethod,
    declared_evidence_use,
    declared_independence,
    declared_method,
)
from motif.agent.core.effects.ids import call_effect_prefix, generation_id
from motif.agent.core.effects.journal import (
    EffectMeta,
    JournalWrite,
    batch_writer,
    declares_durability,
    discard_settled_calls,
    dispatch_limit_of,
    is_blocking,
    is_process_local,
    is_volatile,
    settlement_check,
)
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import ExecutionGuard, OperationKind
from motif.agent.core.mediation.permission import (
    StaticDirectory,
    isolates_tenants,
    permissions_in_tenant,
    tenant_lookup,
)
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import PrincipalRef, TenantId
from motif.agent.core.policy.genesis import is_anchored
from motif.agent.core.policy.holder import register_execution_guard
from motif.agent.core.signing import HmacVerifier, is_symmetric, key_state_of


class Plain:
    pass


class Declaring:
    blocking = True
    durable = False
    process_local = True
    max_batch = 4
    max_dispatch_seconds = 2
    symmetric = False
    method = VerificationMethod.DETERMINISTIC
    independent_of_generator = True
    uses_evidence = False
    anchored = True

    def __init__(self) -> None:
        self.guards: list[ExecutionGuard] = []

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]:
        return [None for _ in writes]

    def dispatch_settled(self, effect_id: str) -> bool:
        return effect_id == "done"

    def discard_settled_calls(self, run_key: str) -> int:
        return len(run_key)

    def add_execution_guard(self, guard: ExecutionGuard) -> None:
        self.guards.append(guard)


class Loose:
    blocking = "yes"
    durable = 0
    process_local = 1
    max_batch = True
    max_dispatch_seconds = None
    symmetric = 0
    method = "deterministic"
    independent_of_generator = 1
    uses_evidence = 0
    anchored = "true"

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]:
        return ()


def test_an_object_that_declares_nothing_gets_the_safe_defaults() -> None:
    plain = Plain()
    assert is_blocking(plain) is False
    assert is_process_local(plain) is False
    assert is_volatile(plain) is True
    assert declares_durability(plain) is False
    assert batch_writer(plain) == (None, 1)
    assert dispatch_limit_of(plain) is None
    assert settlement_check(plain) is None
    assert discard_settled_calls(plain, "run") == 0
    assert is_symmetric(plain) is True
    assert key_state_of(plain, "tag") is None
    assert declared_method(plain) is VerificationMethod.MODEL_BASED
    assert declared_independence(plain) is False
    assert declared_evidence_use(plain) is True
    assert is_anchored(plain) is False
    register_execution_guard(plain, lambda operation: None)


def test_declared_capabilities_are_read_through_their_helper() -> None:
    declaring = Declaring()
    assert is_blocking(declaring) is True
    assert is_process_local(declaring) is True
    assert is_volatile(declaring) is True
    assert batch_writer(declaring) == (declaring.write_many, 4)
    assert dispatch_limit_of(declaring) == 2.0
    check = settlement_check(declaring)
    assert check is not None and check("done") is True and check("open") is False
    assert discard_settled_calls(declaring, "run") == 3
    assert is_symmetric(declaring) is False
    assert declared_method(declaring) is VerificationMethod.DETERMINISTIC
    assert declared_independence(declaring) is True
    assert declared_evidence_use(declaring) is False
    assert is_anchored(declaring) is True
    register_execution_guard(declaring, guard := lambda operation: None)
    assert declaring.guards == [guard]


def test_a_value_that_is_not_exactly_the_declaration_keeps_the_default() -> None:
    loose = Loose()
    assert is_blocking(loose) is False
    assert is_process_local(loose) is False
    assert is_volatile(loose) is True
    assert declares_durability(loose) is False
    assert batch_writer(loose) == (None, 1)
    assert dispatch_limit_of(loose) is None
    assert is_symmetric(loose) is True
    assert declared_method(loose) is VerificationMethod.MODEL_BASED
    assert declared_independence(loose) is False
    assert declared_evidence_use(loose) is True
    assert is_anchored(loose) is False


def test_the_built_in_implementations_declare_their_capabilities() -> None:
    journal = InMemoryJournal()
    assert is_process_local(journal) is True
    assert is_blocking(journal) is False
    assert is_volatile(journal) is True
    assert discard_settled_calls(journal, "run") == 0
    assert is_symmetric(HmacVerifier(b"k")) is True
    assert key_state_of(HmacVerifier(b"k"), "tag") is not None


@pytest.mark.parametrize("limit", [0, -1, True, "1", float("nan"), float("inf")])
def test_a_journal_that_declares_a_bad_dispatch_limit_is_refused(limit: object) -> None:
    class Bad:
        max_dispatch_seconds = limit

    with pytest.raises(ValueError, match="max_dispatch_seconds"):
        dispatch_limit_of(Bad())


def test_discarding_settled_calls_keeps_a_generation_chain_that_is_still_open() -> None:
    journal = InMemoryJournal()
    meta = EffectMeta(
        (OperationKind.TOOL_CALL, "service", "call"), "0" * 64, RecoveryMode.IDEMPOTENT_KEY
    )
    base = f"{call_effect_prefix('run')}tool"
    retried = generation_id(base, 1)
    journal.begin(base, meta)
    for state in (EffectState.AUTHORIZED, EffectState.DISPATCHED, EffectState.FAILED):
        journal.append(base, state)
    journal.begin(retried, meta)
    assert discard_settled_calls(journal, "run") == 0
    assert journal.state_of(base) is EffectState.FAILED
    assert journal.state_of(retried) is EffectState.INTENT_RECORDED


class Forwarding:
    def __init__(self, inner: object) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class SharedJournal(InMemoryJournal):
    blocking = True
    durable = True
    process_local = False
    max_dispatch_seconds = 5

    def dispatch_settled(self, effect_id: str) -> bool:
        return False


def test_a_proxied_journal_keeps_its_declared_capabilities() -> None:
    journal = Forwarding(SharedJournal())
    assert is_blocking(journal) is True
    assert is_volatile(journal) is False
    assert is_process_local(journal) is False
    assert dispatch_limit_of(journal) == 5.0
    check = settlement_check(journal)
    assert check is not None and check("e1") is False
    assert discard_settled_calls(Forwarding(InMemoryJournal()), "run") == 0


def test_capabilities_are_seen_through_a_forwarding_proxy() -> None:
    declaring = Forwarding(Declaring())
    assert batch_writer(declaring)[1] == 4
    assert discard_settled_calls(declaring, "run") == 3
    assert is_symmetric(declaring) is False
    assert key_state_of(Forwarding(HmacVerifier(b"k")), "tag") is not None
    assert declared_method(declaring) is VerificationMethod.DETERMINISTIC
    assert declared_independence(declaring) is True
    assert declared_evidence_use(declaring) is False
    assert is_anchored(declaring) is True


def test_a_proxied_tenant_directory_still_answers_per_tenant() -> None:
    alice = PrincipalRef("user", "alice")
    read = Permission("ledger", "read")
    directory = Forwarding(StaticDirectory(tenants={"t1": {alice: frozenset({read})}}))
    assert tenant_lookup(directory) is not None
    assert isolates_tenants(directory) is True
    assert permissions_in_tenant(directory, alice, TenantId("t1")) == frozenset({read})
    assert permissions_in_tenant(directory, alice, TenantId("t2")) == frozenset()


def test_a_proxied_policy_sink_still_receives_the_execution_guard() -> None:
    sink = Declaring()
    register_execution_guard(Forwarding(sink), guard := lambda operation: None)
    assert sink.guards == [guard]
