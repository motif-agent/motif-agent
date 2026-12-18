from collections.abc import Callable, Sequence
from typing import Any

import pytest

from motif.agent.core.assurance.receipt import (
    VerificationMethod,
    declared_evidence_use,
    declared_independence,
    declared_method,
)
from motif.agent.core.checks import DeclarationError
from motif.agent.core.effects.ids import call_effect_prefix, generation_id
from motif.agent.core.effects.journal import (
    EffectMeta,
    JournalContractError,
    JournalWrite,
    journal_traits,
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
from motif.agent.core.policy.holder import register_execution_guard
from motif.agent.core.signing import HmacVerifier, is_symmetric, key_state_of
from motif.agent.core.state_log import is_anchored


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
    tenant_scoped = "yes"

    def permissions_for(
        self, principal: PrincipalRef, tenant_id: TenantId
    ) -> frozenset[Permission]:
        return frozenset()

    symmetric = 0
    method = "deterministic"
    independent_of_generator = 1
    uses_evidence = 0
    anchored = "true"


def test_an_object_that_declares_nothing_gets_the_safe_defaults() -> None:
    plain = Plain()
    with pytest.raises(
        JournalContractError, match="Plain declares durable, which must be declared"
    ):
        journal_traits(plain)

    class OnlyDurable:
        durable = True

    traits = journal_traits(OnlyDurable())
    assert (traits.blocking, traits.process_local, traits.declares_process_locality) == (
        False,
        False,
        False,
    )
    assert (traits.write_many, traits.max_batch, traits.dispatch_limit) == (None, 1, None)
    assert (traits.settled, traits.discard_settled_calls, traits.close, traits.owner_pid) == (
        None,
        None,
        None,
        None,
    )
    assert is_symmetric(plain) is True
    assert key_state_of(plain, "tag") is None
    assert declared_method(plain) is VerificationMethod.MODEL_BASED
    assert declared_independence(plain) is False
    assert declared_evidence_use(plain) is True
    assert is_anchored(plain) is False
    register_execution_guard(plain, lambda operation: None)


def test_declared_capabilities_are_read_through_their_helper() -> None:
    declaring = Declaring()
    traits = journal_traits(declaring)
    assert (traits.blocking, traits.process_local, traits.durable) == (True, True, False)
    assert (traits.write_many, traits.max_batch) == (declaring.write_many, 4)
    assert traits.dispatch_limit == 2.0
    assert traits.settled is not None and traits.settled("done") is True
    assert traits.settled("open") is False
    assert traits.discard_settled_calls is not None
    assert traits.discard_settled_calls("run") == 3
    assert is_symmetric(declaring) is False
    assert declared_method(declaring) is VerificationMethod.DETERMINISTIC
    assert declared_independence(declaring) is True
    assert declared_evidence_use(declaring) is False
    assert is_anchored(declaring) is True
    register_execution_guard(declaring, guard := lambda operation: None)
    assert declaring.guards == [guard]


@pytest.mark.parametrize(
    ("member", "value"),
    [
        ("durable", 0),
        ("blocking", "yes"),
        ("process_local", 1),
        ("owner_pid", "42"),
        ("max_batch", True),
        ("max_batch", 0),
        ("write_many", "not a method"),
        ("dispatch_settled", True),
        ("discard_settled_calls", 3),
    ],
)
def test_a_journal_member_declared_with_the_wrong_type_is_refused(
    member: str, value: object
) -> None:
    class Wrong(Declaring):
        durable = True

    journal = Wrong()
    setattr(journal, member, value)
    with pytest.raises(JournalContractError, match=f"Wrong declares {member}, which must be"):
        journal_traits(journal)


def test_write_many_without_max_batch_is_refused() -> None:
    class NoBatchSize:
        durable = True

        def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]:
            return ()

    with pytest.raises(JournalContractError, match="max_batch"):
        journal_traits(NoBatchSize())


@pytest.mark.parametrize(
    ("read", "member"),
    [
        (is_symmetric, "symmetric"),
        (declared_method, "method"),
        (declared_independence, "independent_of_generator"),
        (declared_evidence_use, "uses_evidence"),
        (is_anchored, "anchored"),
        (isolates_tenants, "tenant_scoped"),
    ],
)
def test_a_value_that_is_not_exactly_the_declaration_is_refused(
    read: Callable[[Any], object], member: str
) -> None:
    with pytest.raises(DeclarationError, match=f"Loose declares {member}, which must be"):
        read(Loose())


@pytest.mark.parametrize(
    ("read", "member"),
    [
        (lambda owner: key_state_of(owner, "tag"), "key_state"),
        (
            lambda owner: register_execution_guard(owner, lambda operation: None),
            "add_execution_guard",
        ),
        (tenant_lookup, "permissions_for"),
    ],
)
def test_a_declared_method_that_cannot_be_called_is_refused(
    read: Callable[[Any], object], member: str
) -> None:
    class NotCallable:
        pass

    owner = NotCallable()
    setattr(owner, member, "not a method")
    with pytest.raises(
        DeclarationError, match=f"NotCallable declares {member}, which must be a method"
    ):
        read(owner)


def test_the_built_in_implementations_declare_their_capabilities() -> None:
    journal = InMemoryJournal()
    traits = journal_traits(journal)
    assert (traits.process_local, traits.blocking, traits.durable) == (True, False, False)
    assert traits.discard_settled_calls is not None
    assert traits.discard_settled_calls("run") == 0
    assert is_symmetric(HmacVerifier(b"k")) is True
    assert key_state_of(HmacVerifier(b"k"), "tag") is not None


@pytest.mark.parametrize("limit", [0, -1, True, "1", float("nan"), float("inf")])
def test_a_journal_that_declares_a_bad_dispatch_limit_is_refused(limit: object) -> None:
    class Bad:
        durable = True
        max_dispatch_seconds = limit

    with pytest.raises(JournalContractError, match="max_dispatch_seconds"):
        journal_traits(Bad())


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
    assert journal.discard_settled_calls("run") == 0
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
    traits = journal_traits(Forwarding(SharedJournal()))
    assert (traits.blocking, traits.durable, traits.process_local) == (True, True, False)
    assert traits.dispatch_limit == 5.0
    assert traits.settled is not None and traits.settled("e1") is False
    discard = journal_traits(Forwarding(InMemoryJournal())).discard_settled_calls
    assert discard is not None and discard("run") == 0


def test_capabilities_are_seen_through_a_forwarding_proxy() -> None:
    declaring = Forwarding(Declaring())
    traits = journal_traits(declaring)
    assert traits.max_batch == 4
    assert traits.discard_settled_calls is not None and traits.discard_settled_calls("run") == 3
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
