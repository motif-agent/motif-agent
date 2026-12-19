import asyncio
import os
import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

psycopg = pytest.importorskip("psycopg")

from tystio.agent._internal.runtime.effects.managed import ManagedEffect  # noqa: E402
from tystio.agent.ext.storage.postgres import PostgresEffectJournal, create_schema  # noqa: E402
from tystio.agent.kernel.effects.errors import IllegalTransition, JournalUnavailable  # noqa: E402
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode  # noqa: E402
from tystio.agent.kernel.operation import OperationKind  # noqa: E402
from tystio.agent.ports.journal import EffectMeta  # noqa: E402

DSN_VARIABLE = "TYSTIO_TEST_POSTGRES_DSN"
LIVE_DSN = os.environ.get(DSN_VARIABLE, "")
META = EffectMeta((OperationKind.TOOL_CALL, "crm", "update"), "a" * 64, RecoveryMode.NONE)
S = EffectState
NO_KERNEL: Any = None

pytestmark = pytest.mark.skipif(not LIVE_DSN, reason=f"{DSN_VARIABLE} is not set")


@pytest.fixture
def dsn() -> Iterator[str]:
    schema = f"tystio_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(LIVE_DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    scoped = psycopg.conninfo.make_conninfo(LIVE_DSN, options=f"-csearch_path={schema}")
    create_schema(scoped)
    try:
        yield scoped
    finally:
        with psycopg.connect(LIVE_DSN, autocommit=True) as admin:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def journal_on(dsn: str, owner: str, lease_seconds: float = 30.0) -> PostgresEffectJournal:
    return PostgresEffectJournal(dsn, owner_id=owner, lease_seconds=lease_seconds)


def dispatched(journal: PostgresEffectJournal, effect_id: str) -> None:
    journal.begin(effect_id, META)
    journal.append(effect_id, S.AUTHORIZED)
    journal.append(effect_id, S.DISPATCHED)


def test_records_survive_a_new_connection_and_a_second_begin_is_refused(dsn: str) -> None:
    first = journal_on(dsn, "a")
    dispatched(first, "e1")
    first.append("e1", S.CONFIRMED)
    first.close()
    second = journal_on(dsn, "b")
    try:
        assert second.state_of("e1") is S.CONFIRMED
        assert second.history("e1") == (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED, S.CONFIRMED)
        assert second.meta_of("e1") == META
        with pytest.raises(IllegalTransition, match="already has a record"):
            second.begin("e1", META)
    finally:
        second.close()


def test_a_leased_effect_is_neither_listed_nor_writable_by_another_owner(dsn: str) -> None:
    holder = journal_on(dsn, "holder")
    other = journal_on(dsn, "other")
    try:
        dispatched(holder, "e1")
        assert other.unfinished() == ()
        with pytest.raises(IllegalTransition, match="held by holder"):
            other.append("e1", S.UNKNOWN)
        holder.append("e1", S.CONFIRMED)
        assert other.state_of("e1") is S.CONFIRMED
    finally:
        holder.close()
        other.close()


def test_after_the_lease_ends_another_replica_recovers_the_effect(dsn: str) -> None:
    crashed = journal_on(dsn, "crashed", lease_seconds=1.0)
    dispatched(crashed, "sent")
    crashed.begin("intended", META)
    crashed.close()
    survivor = journal_on(dsn, "survivor")
    try:
        assert survivor.unfinished() == ()
        time.sleep(1.2)
        effects = ManagedEffect(NO_KERNEL, survivor, {})
        assert asyncio.run(effects.arecover()) == {"intended": S.ABANDONED, "sent": S.UNKNOWN}
        assert survivor.unfinished() == ()
    finally:
        survivor.close()


def test_replicas_that_recover_at_the_same_time_close_each_effect_once(dsn: str) -> None:
    crashed = journal_on(dsn, "crashed", lease_seconds=1.0)
    for index in range(20):
        dispatched(crashed, f"e{index:02}")
    crashed.close()
    time.sleep(1.2)
    replicas = [journal_on(dsn, f"replica-{n}") for n in range(3)]
    results: list[dict[str, EffectState]] = []
    failures: list[BaseException] = []
    start = threading.Barrier(len(replicas))

    def recover(journal: PostgresEffectJournal) -> None:
        start.wait()
        try:
            results.append(asyncio.run(ManagedEffect(NO_KERNEL, journal, {}).arecover()))
        except BaseException as failure:
            failures.append(failure)

    threads = [threading.Thread(target=recover, args=(journal,)) for journal in replicas]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    try:
        assert failures == []
        closed = [effect_id for result in results for effect_id in result]
        assert sorted(closed) == [f"e{index:02}" for index in range(20)]
        assert all(state is S.UNKNOWN for result in results for state in result.values())
    finally:
        for journal in replicas:
            journal.close()


def test_a_transition_lost_with_the_connection_stops_renewing_its_lease(dsn: str) -> None:
    journal = journal_on(dsn, "worker", lease_seconds=3.0)
    try:
        dispatched(journal, "e1")
        connection = journal._connection
        assert connection is not None
        with psycopg.connect(LIVE_DSN, autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (connection.info.backend_pid,))
        with pytest.raises(JournalUnavailable):
            journal.append("e1", S.CONFIRMED)
        assert journal.state_of("e1") is S.DISPATCHED
        assert journal.renew_leases() == 0
    finally:
        journal.close()


def test_a_row_locked_elsewhere_fails_the_write_instead_of_waiting(dsn: str) -> None:
    journal = journal_on(dsn, "worker", lease_seconds=1.5)
    try:
        dispatched(journal, "e1")
        with psycopg.connect(dsn) as blocker:
            blocker.execute("SELECT 1 FROM agent_effects WHERE effect_id = 'e1' FOR UPDATE")
            started = time.monotonic()
            with pytest.raises(JournalUnavailable):
                journal.append("e1", S.CONFIRMED)
            waited = time.monotonic() - started
            blocker.rollback()
        assert waited < 1.5
        journal.append("e1", S.CONFIRMED)
        assert journal.state_of("e1") is S.CONFIRMED
    finally:
        journal.close()


def test_a_dispatched_effect_is_recovered_only_after_its_dispatch_deadline(dsn: str) -> None:
    crashed = PostgresEffectJournal(
        dsn, owner_id="crashed", lease_seconds=0.5, max_dispatch_seconds=2.0
    )
    dispatched(crashed, "sent")
    crashed.close()
    survivor = journal_on(dsn, "survivor")
    try:
        time.sleep(0.8)
        assert survivor.unfinished() == ()
        assert survivor.dispatch_settled("sent") is False
        time.sleep(1.5)
        assert survivor.dispatch_settled("sent") is True
        assert asyncio.run(ManagedEffect(NO_KERNEL, survivor, {}).arecover()) == {"sent": S.UNKNOWN}
    finally:
        survivor.close()


def test_an_existing_table_gains_the_deadline_column_and_old_rows_keep_the_lease_rule(
    dsn: str,
) -> None:
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute("ALTER TABLE agent_effects DROP COLUMN dispatch_deadline")
    unmigrated = journal_on(dsn, "old")
    try:
        with pytest.raises(JournalUnavailable, match="run create_schema"):
            dispatched(unmigrated, "e1")
    finally:
        unmigrated.close()
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(
            "INSERT INTO agent_effects (effect_id, route_kind, route_resource, route_action,"
            " payload_digest, recovery, state, steps, owner_id, lease_until)"
            " VALUES ('legacy', 'tool_call', 'crm', 'update', %s, 'none', 'dispatched', 3,"
            " 'gone', now() - interval '1 second')",
            ("a" * 64,),
        )
    create_schema(dsn)
    survivor = journal_on(dsn, "survivor")
    try:
        assert survivor.unfinished() == ("legacy",)
        assert survivor.dispatch_settled("legacy") is True
    finally:
        survivor.close()


def settled(journal: PostgresEffectJournal, effect_id: str, state: EffectState) -> None:
    dispatched(journal, effect_id)
    journal.append(effect_id, state)


def test_settled_calls_of_a_finished_run_are_deleted_and_the_rest_kept(dsn: str) -> None:
    journal = journal_on(dsn, "a")
    try:
        settled(journal, "c:run1:parse:1", S.CONFIRMED)
        settled(journal, "c:run1:parse:2", S.FAILED)
        dispatched(journal, "c:run1:parse:3")
        settled(journal, "c:run1:send:1", S.FAILED)
        settled(journal, "c:run1:send:1#1", S.CONFIRMED)
        settled(journal, "c:run10:parse:1", S.CONFIRMED)
        settled(journal, "g:transfer", S.CONFIRMED)
        assert journal.discard_settled_calls("run1") == 2
        assert journal.state_of("c:run1:parse:1") is None
        assert journal.state_of("c:run1:parse:2") is None
        with pytest.raises(KeyError):
            journal.history("c:run1:parse:1")
        assert journal.state_of("c:run1:parse:3") is S.DISPATCHED
        assert journal.state_of("c:run1:send:1") is S.FAILED
        assert journal.state_of("c:run1:send:1#1") is S.CONFIRMED
        assert journal.state_of("c:run10:parse:1") is S.CONFIRMED
        assert journal.state_of("g:transfer") is S.CONFIRMED
        assert journal.discard_settled_calls("run1") == 0
    finally:
        journal.close()


def test_only_the_calls_this_journal_began_are_deleted(dsn: str) -> None:
    first, second = journal_on(dsn, "a"), journal_on(dsn, "b")
    try:
        settled(first, "c:run1:parse:1", S.CONFIRMED)
        assert second.discard_settled_calls("run1") == 0
        assert first.state_of("c:run1:parse:1") is S.CONFIRMED
        assert first.discard_settled_calls("run1") == 1
    finally:
        first.close()
        second.close()
