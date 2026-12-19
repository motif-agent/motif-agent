import json
import logging
import os
import re
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any

import psycopg
import pytest

from forking_support import FORKING, in_forked_child
from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent.ext.storage import postgres as effects_postgres
from tystio.agent.ext.storage.postgres import SCHEMA_SQL, PostgresEffectJournal, create_schema
from tystio.agent.kernel.effects.errors import IllegalTransition, JournalUnavailable
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.ports.journal import EffectMeta

META = EffectMeta((OperationKind.TOOL_CALL, "crm", "update"), "d" * 64, RecoveryMode.IDEMPOTENT_KEY)
S = EffectState


@dataclass
class Row:
    kind: str
    resource: str
    action: str
    digest: str
    recovery: str
    state: str
    steps: int
    owner: str | None
    leased: bool


class FakeDatabase:
    def __init__(self) -> None:
        self.rows: dict[str, Row] = {}
        self.transitions: list[tuple[str, int, str, str]] = []
        self.queries: list[tuple[str, tuple[Any, ...]]] = []
        self.fail_next: Exception | None = None
        self.renew_results: list[int | Exception] = []
        self.connects: list[dict[str, Any]] = []
        self.connections: list[FakeConnection] = []
        self.lock = threading.Lock()


class FakeCursor:
    def __init__(self, database: FakeDatabase) -> None:
        self.db = database
        self.rowcount = -1
        self._rows: list[Any] = []

    def execute(self, query: str, parameters: tuple[Any, ...]) -> None:
        db = self.db
        with db.lock:
            db.queries.append((query, parameters))
            if db.fail_next is not None:
                error, db.fail_next = db.fail_next, None
                raise error
            self._dispatch(query, parameters)

    def _dispatch(self, query: str, p: tuple[Any, ...]) -> None:
        db = self.db
        if query.startswith("INSERT INTO agent_effects "):
            if p[0] in db.rows:
                self.rowcount = 0
                return
            db.rows[p[0]] = Row(p[1], p[2], p[3], p[4], p[5], p[6], 1, p[7], True)
            self.rowcount = 1
        elif query.startswith("INSERT INTO agent_effect_transitions"):
            db.transitions.append((p[0], p[1], p[2], p[3]))
        elif query.startswith("SELECT state, steps, owner_id"):
            row = db.rows.get(p[0])
            self._rows = [] if row is None else [(row.state, row.steps, row.owner, row.leased)]
        elif query.startswith("UPDATE agent_effects SET state"):
            row = db.rows[p[7]]
            row.state, row.steps, row.owner, row.leased = p[0], p[1], p[2], bool(p[3])
        elif query.startswith("UPDATE agent_effects SET lease_until"):
            result = db.renew_results.pop(0) if db.renew_results else None
            if isinstance(result, Exception):
                raise result
            self.rowcount = (
                result
                if result is not None
                else sum(
                    1
                    for effect_id, r in db.rows.items()
                    if r.owner == p[1] and r.state in p[2] and effect_id in p[3]
                )
            )
        elif query.startswith("SELECT state FROM agent_effects"):
            row = db.rows.get(p[0])
            self._rows = [] if row is None else [(row.state,)]
        elif query.startswith("SELECT route_kind"):
            row = db.rows.get(p[0])
            self._rows = (
                []
                if row is None
                else [(row.kind, row.resource, row.action, row.digest, row.recovery)]
            )
        elif query.startswith("SELECT state FROM agent_effect_transitions"):
            steps = sorted((s, state) for e, s, state, _ in db.transitions if e == p[0])
            self._rows = [(state,) for _, state in steps]
        elif query.startswith("SELECT effect_id FROM agent_effects"):
            states, limit = p
            ids = sorted(
                effect_id for effect_id, r in db.rows.items() if r.state in states and not r.leased
            )
            self._rows = [(effect_id,) for effect_id in ids[:limit]]
        else:
            raise AssertionError(f"unexpected query {query}")

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[Any]:
        return list(self._rows)

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeConnection:
    def __init__(self, database: FakeDatabase) -> None:
        self.db = database
        self.closed = False
        self.executed: list[str] = []

    def transaction(self) -> "nullcontext[None]":
        return nullcontext()

    def cursor(self) -> FakeCursor:
        return FakeCursor(self.db)

    def execute(self, query: str) -> None:
        self.executed.append(query)

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> "FakeConnection":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> FakeDatabase:
    db = FakeDatabase()

    def connect(dsn: str, **kwargs: Any) -> FakeConnection:
        db.connects.append({"dsn": dsn, **kwargs})
        connection = FakeConnection(db)
        db.connections.append(connection)
        return connection

    monkeypatch.setattr(psycopg, "connect", connect)
    return db


@contextmanager
def opened(**options: Any) -> Iterator[PostgresEffectJournal]:
    journal = PostgresEffectJournal(
        "postgresql://fake", owner_id=options.pop("owner_id", "w1"), lease_seconds=3600, **options
    )
    try:
        yield journal
    finally:
        journal.close()


def test_constructor_validation() -> None:
    with pytest.raises(ValueError, match="owner_id: must be a non-empty string"):
        PostgresEffectJournal("x", owner_id="")
    with pytest.raises(ValueError, match="owner_id: must be a non-empty string"):
        PostgresEffectJournal("x", owner_id="   ")
    with pytest.raises(ValueError, match="lease_seconds: must be positive"):
        PostgresEffectJournal("x", owner_id="w", lease_seconds=0)
    with pytest.raises(ValueError, match="renew_interval_seconds"):
        PostgresEffectJournal("x", owner_id="w", lease_seconds=10, renew_interval_seconds=0)
    with pytest.raises(ValueError, match="max_listed: must be at least 1"):
        PostgresEffectJournal("x", owner_id="w", max_listed=0)
    assert PostgresEffectJournal("x", owner_id="w").owner_id == "w"
    with pytest.raises(ValueError, match="statement_timeout_seconds: must be positive"):
        PostgresEffectJournal("x", owner_id="w", statement_timeout_seconds=0)


def test_statements_wait_as_long_as_locks_unless_given_their_own_timeout(
    database: FakeDatabase,
) -> None:
    with opened(renew_interval_seconds=2) as journal:
        journal.state_of("e1")
    with opened(renew_interval_seconds=2, statement_timeout_seconds=7.5) as journal:
        journal.state_of("e1")
    assert [c.executed for c in database.connections] == [
        ["SET lock_timeout = 2000", "SET statement_timeout = 2000"],
        ["SET lock_timeout = 2000", "SET statement_timeout = 7500"],
    ]


def test_a_closed_journal_does_not_connect_again(database: FakeDatabase) -> None:
    with opened() as journal:
        journal.state_of("e1")
    journal.close()
    with pytest.raises(JournalUnavailable, match="journal: closed"):
        journal.state_of("e1")
    assert len(database.connections) == 1
    assert database.connections[0].closed is True


def test_create_schema_runs_the_ddl_with_autocommit(database: FakeDatabase) -> None:
    create_schema("postgresql://fake")
    assert database.connects == [{"dsn": "postgresql://fake", "autocommit": True}]
    assert database.connections[0].executed == [SCHEMA_SQL]
    assert database.connections[0].closed is True


def test_begin_append_and_reads(database: FakeDatabase) -> None:
    with opened(connect_timeout_seconds=7) as journal:
        journal.begin("e1", META)
        assert journal.renewing_leases is True
        journal.append("e1", S.AUTHORIZED)
        journal.append("e1", S.DISPATCHED)
        assert journal.state_of("e1") is S.DISPATCHED
        assert journal.state_of("missing") is None
        assert journal.meta_of("e1") == META
        assert journal.history("e1") == (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED)
        assert journal.unfinished() == ()
        database.rows["e1"].leased = False
        assert journal.unfinished() == ("e1",)
        journal.append("e1", S.CONFIRMED)
        assert journal.unfinished() == ()
        row = database.rows["e1"]
        assert (row.state, row.steps, row.owner, row.leased) == ("confirmed", 4, None, False)
    assert database.transitions == [
        ("e1", 1, "intent_recorded", "w1"),
        ("e1", 2, "authorized", "w1"),
        ("e1", 3, "dispatched", "w1"),
        ("e1", 4, "confirmed", "w1"),
    ]
    insert = next(p for q, p in database.queries if q.startswith("INSERT INTO agent_effects "))
    assert insert == (
        "e1",
        "tool_call",
        "crm",
        "update",
        "d" * 64,
        "idempotent_key",
        "intent_recorded",
        "w1",
        3600,
    )
    assert database.connects == [
        {"dsn": "postgresql://fake", "autocommit": True, "connect_timeout": 7}
    ]
    assert database.connections[0].closed is True


def test_unfinished_query_passes_states_and_limit_and_ignores_the_owner(
    database: FakeDatabase,
) -> None:
    with opened(max_listed=2) as journal:
        for effect_id in ("c", "a", "b"):
            journal.begin(effect_id, META)
        assert journal.unfinished() == ()
        for row in database.rows.values():
            row.leased = False
        assert journal.unfinished() == ("a", "b")
    query, parameters = next(
        (q, p) for q, p in database.queries if q.startswith("SELECT effect_id")
    )
    assert parameters == (["authorized", "dispatched", "intent_recorded"], 2)
    assert "LIMIT %s" in query
    assert "owner_id" not in query
    assert "lease_until IS NULL OR lease_until <= now()" in query


def test_refusals_for_duplicates_missing_and_illegal_transitions(database: FakeDatabase) -> None:
    with opened() as journal:
        journal.begin("e1", META)
        with pytest.raises(IllegalTransition, match="'e1' already has a record"):
            journal.begin("e1", META)
        with pytest.raises(KeyError):
            journal.append("ghost", S.AUTHORIZED)
        with pytest.raises(IllegalTransition, match="cannot go from intent_recorded to dispatched"):
            journal.append("e1", S.DISPATCHED)
        with pytest.raises(KeyError):
            journal.meta_of("ghost")
        with pytest.raises(KeyError):
            journal.history("ghost")
    assert [t[1] for t in database.transitions] == [1]


def test_a_live_lease_of_another_owner_blocks_and_an_expired_one_is_taken_over(
    database: FakeDatabase,
) -> None:
    with opened(owner_id="w1") as first:
        first.begin("e1", META)
    with opened(owner_id="w2") as second:
        with pytest.raises(IllegalTransition, match="'e1' is held by w1 until its lease ends"):
            second.append("e1", S.AUTHORIZED)
        assert second.unfinished() == ()
        database.rows["e1"].leased = False
        assert second.unfinished() == ("e1",)
        second.append("e1", S.AUTHORIZED)
        assert database.rows["e1"].owner == "w2"
        assert database.transitions[-1] == ("e1", 2, "authorized", "w2")


def test_database_errors_become_journal_unavailable_and_reconnect(database: FakeDatabase) -> None:
    with opened() as journal:
        journal.begin("e1", META)
        database.fail_next = psycopg.OperationalError("server closed the connection")
        with pytest.raises(JournalUnavailable, match="postgres.py: transaction: OperationalError"):
            journal.state_of("e1")
        assert database.connections[0].closed is True
        assert journal.state_of("e1") is S.INTENT_RECORDED
        assert len(database.connects) == 2
        database.connections[1].closed = True
        assert journal.history("e1") == (S.INTENT_RECORDED,)
        assert len(database.connects) == 3
        database.fail_next = psycopg.errors.UniqueViolation("dup")
        with pytest.raises(JournalUnavailable, match="UniqueViolation"):
            journal.append("e1", S.AUTHORIZED)
        assert journal.state_of("e1") is S.INTENT_RECORDED


def test_renew_leases_counts_held_unfinished_effects(database: FakeDatabase) -> None:
    with opened() as journal:
        journal.begin("e1", META)
        journal.begin("e2", META)
        journal.append("e2", S.ABANDONED)
        assert journal.renew_leases() == 1


def wait_until(condition: Any) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.005)


def test_background_renewal_survives_failures_and_stops_when_idle(
    database: FakeDatabase, caplog: pytest.LogCaptureFixture
) -> None:
    database.renew_results = [psycopg.OperationalError("blip"), 1, 0]
    journal = PostgresEffectJournal(
        "postgresql://fake", owner_id="w1", lease_seconds=1, renew_interval_seconds=0.01
    )
    try:
        with caplog.at_level(logging.WARNING, logger=effects_postgres.__name__):
            journal.begin("e1", META)
            wait_until(lambda: not journal.renewing_leases)
        assert database.renew_results == []
        assert "failed: ext/storage/postgres.py: transaction: OperationalError" in caplog.text
        renewals = [
            q for q, _ in database.queries if q.startswith("UPDATE agent_effects SET lease")
        ]
        assert len(renewals) == 3
        journal.append("e1", S.AUTHORIZED)
        assert journal.renewing_leases is True
    finally:
        journal.close()
    assert journal.renewing_leases is False


def test_the_default_owner_id_is_unique_per_journal_and_explicit_ones_are_kept() -> None:
    first = PostgresEffectJournal("x")
    second = PostgresEffectJournal("x")
    pattern = re.escape(f"{socket.gethostname()}:{os.getpid()}:") + "[0-9a-f]{16}"
    assert re.fullmatch(pattern, first.owner_id)
    assert re.fullmatch(pattern, second.owner_id)
    assert first.owner_id != second.owner_id
    assert PostgresEffectJournal("x", owner_id="replica").owner_id == "replica"
    assert first.blocking is True


async def test_recovery_leaves_effects_with_a_live_lease_alone_even_under_the_same_owner_id(
    database: FakeDatabase,
) -> None:
    with opened(owner_id="shared") as running, opened(owner_id="shared") as restarted:
        running.begin("e1", META)
        running.append("e1", S.AUTHORIZED)
        running.append("e1", S.DISPATCHED)
        recovering: Any = None
        effects = ManagedEffect(recovering, restarted, {})
        assert restarted.unfinished() == ()
        assert await effects.arecover() == {}
        running.append("e1", S.CONFIRMED)
        assert running.state_of("e1") is S.CONFIRMED
        running.begin("e2", META)
        database.rows["e2"].leased = False
        assert await effects.arecover() == {"e2": S.ABANDONED}


async def test_arecover_leaves_effects_with_a_live_lease_alone(database: FakeDatabase) -> None:
    with opened(owner_id="shared") as running, opened(owner_id="shared") as restarted:
        running.begin("e1", META)
        recovering: Any = None
        effects = ManagedEffect(recovering, restarted, {})
        assert await effects.arecover() == {}
        database.rows["e1"].leased = False
        assert await effects.arecover() == {"e1": S.ABANDONED}


def test_renewal_covers_only_the_effects_this_journal_is_working_on(
    database: FakeDatabase,
) -> None:
    with opened(owner_id="shared") as first, opened(owner_id="shared") as second:
        first.begin("e1", META)
        second.begin("e2", META)
        second.begin("e3", META)
        second.append("e3", S.ABANDONED)
        assert first.renew_leases() == 1
        assert second.renew_leases() == 1
        second.append("e2", S.ABANDONED)
        assert second.renew_leases() == 0
    renewals = [p for q, p in database.queries if q.startswith("UPDATE agent_effects SET lease")]
    assert [p[3] for p in renewals] == [["e1"], ["e2"]]


@FORKING
@pytest.mark.parametrize("explicit", [True, False])
def test_a_forked_child_drops_the_connection_and_restarts_lease_renewal(
    database: FakeDatabase, explicit: bool
) -> None:
    journal = PostgresEffectJournal(
        "postgresql://fake", owner_id="replica" if explicit else None, lease_seconds=3600
    )
    try:
        journal.begin("e1", META)
        assert journal.renewing_leases is True
        parent_owner = journal.owner_id

        def child() -> str:
            before = journal.renewing_leases
            inherited = database.connections[0]
            dropped = journal._connection is None
            held = journal.renew_leases()
            journal.begin("e2", META)
            report = {
                "renewing_before": before,
                "dropped": dropped,
                "inherited_closed": inherited.closed,
                "held": held,
                "connects": len(database.connects),
                "renewing_after": journal.renewing_leases,
                "same_owner": journal.owner_id == parent_owner,
                "recorded_owner": database.rows["e2"].owner == journal.owner_id,
                "pid_in_owner": f":{os.getpid()}:" in journal.owner_id,
            }
            return json.dumps(report)

        assert json.loads(in_forked_child(child)) == {
            "renewing_before": False,
            "dropped": True,
            "inherited_closed": False,
            "held": 0,
            "connects": 2,
            "renewing_after": True,
            "same_owner": explicit,
            "recorded_owner": True,
            "pid_in_owner": not explicit,
        }
        assert journal.owner_id == parent_owner
        assert journal.renewing_leases is True
        assert journal.renew_leases() == 1
        assert len(database.connects) == 1
        assert database.connections[0].closed is False
    finally:
        journal.close()


def test_background_renewal_survives_an_unexpected_error(
    database: FakeDatabase, caplog: pytest.LogCaptureFixture
) -> None:
    database.renew_results = [RuntimeError("driver bug with a secret dsn"), 1, 0]
    journal = PostgresEffectJournal(
        "postgresql://fake", owner_id="w1", lease_seconds=1, renew_interval_seconds=0.01
    )
    try:
        with caplog.at_level(logging.WARNING, logger=effects_postgres.__name__):
            journal.begin("e1", META)
            wait_until(lambda: not journal.renewing_leases)
        assert database.renew_results == []
        assert "renew_leases: failed: RuntimeError" in caplog.text
        assert "secret dsn" not in caplog.text
    finally:
        journal.close()


def test_a_stored_value_this_version_does_not_know_is_journal_unavailable(
    database: FakeDatabase,
) -> None:
    with opened() as journal:
        journal.begin("e1", META)
        database.rows["e1"].state = "teleported"
        database.transitions.append(("e1", 2, "teleported", "w1"))
        for read in (journal.state_of, journal.history):
            with pytest.raises(JournalUnavailable, match="stored record: state is not one"):
                read("e1")
        with pytest.raises(JournalUnavailable, match="stored record: state is not one"):
            journal.append("e1", S.AUTHORIZED)
        database.rows["e1"].recovery = "telepathy"
        with pytest.raises(JournalUnavailable, match="route kind or recovery mode is not one"):
            journal.meta_of("e1")
