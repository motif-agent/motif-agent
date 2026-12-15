import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from typing import Any

import psycopg
import pytest

from motif.agent.core.effects.journal import EffectMeta, is_volatile
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.ext.storage.postgres import PostgresEffectJournal

META = EffectMeta((OperationKind.TOOL_CALL, "r", "a"), "0" * 64, RecoveryMode.NONE)


class FakeDatabase:
    def __init__(self) -> None:
        self.effects: dict[str, list[Any]] = {}
        self.renewals = 0
        self.lock = threading.Lock()


class FakeCursor:
    def __init__(self, database: FakeDatabase) -> None:
        self._database = database
        self.rowcount = 0
        self._row: Any = None

    def execute(self, query: str, parameters: tuple[Any, ...]) -> None:
        effects = self._database.effects
        if query.startswith("INSERT INTO agent_effects "):
            effects[parameters[0]] = [parameters[6], 1, parameters[7]]
            self.rowcount = 1
        elif query.startswith("SELECT state, steps, owner_id"):
            state, steps, owner = effects[parameters[0]]
            self._row = (state, steps, owner, True)
        elif query.startswith("UPDATE agent_effects SET state"):
            effects[parameters[7]] = [parameters[0], parameters[1], parameters[2]]
        elif query.startswith("UPDATE agent_effects SET lease_until"):
            with self._database.lock:
                self._database.renewals += 1
            self.rowcount = sum(
                1
                for state, _, owner in effects.values()
                if owner == parameters[1] and state in parameters[2]
            )

    def fetchone(self) -> Any:
        return self._row

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeConnection:
    closed = False

    def __init__(self, database: FakeDatabase) -> None:
        self._database = database
        self.settings: list[str] = []

    def execute(self, query: str) -> None:
        self.settings.append(query)

    def transaction(self) -> "nullcontext[None]":
        return nullcontext()

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._database)

    def close(self) -> None:
        self.closed = True


@contextmanager
def journal(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[PostgresEffectJournal, FakeDatabase]]:
    database = FakeDatabase()
    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: FakeConnection(database))
    opened = PostgresEffectJournal("postgresql://fake", owner_id="worker-1", lease_seconds=0.3)
    try:
        yield opened, database
    finally:
        opened.close()


def wait_until(condition: Any, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_leases_are_renewed_while_an_effect_is_in_flight(monkeypatch: pytest.MonkeyPatch) -> None:
    with journal(monkeypatch) as (effects, database):
        effects.begin("e1", META)
        wait_until(lambda: database.renewals >= 3)
        effects.append("e1", EffectState.AUTHORIZED)
        effects.append("e1", EffectState.DISPATCHED)
        effects.append("e1", EffectState.CONFIRMED)
        wait_until(lambda: not effects.renewing_leases)
        settled = database.renewals
        time.sleep(0.3)
        assert database.renewals == settled


def test_closing_stops_lease_renewal(monkeypatch: pytest.MonkeyPatch) -> None:
    with journal(monkeypatch) as (effects, database):
        effects.begin("e1", META)
        effects.close()
        assert not effects.renewing_leases
        stopped = database.renewals
        time.sleep(0.3)
        assert database.renewals == stopped


def test_the_renew_interval_must_be_below_the_lease() -> None:
    with pytest.raises(ValueError, match="renew_interval_seconds"):
        PostgresEffectJournal(
            "postgresql://fake", owner_id="w", lease_seconds=1, renew_interval_seconds=1
        )


def test_the_postgres_journal_declares_itself_durable() -> None:
    assert PostgresEffectJournal.durable is True
    assert is_volatile(PostgresEffectJournal) is False


def test_discarding_settled_calls_without_a_database_keeps_them_and_warns(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal = PostgresEffectJournal("host=/nonexistent port=1", connect_timeout_seconds=1)
    assert journal.discard_settled_calls("run1") == 0
    monkeypatch.setattr(journal, "_call_ids", {"run1": {"c:run1:parse:1"}})
    with caplog.at_level("WARNING"):
        assert journal.discard_settled_calls("run1") == 0
    assert "discard_settled_calls: kept the records of 'run1'" in caplog.text
    journal.close()
