import logging
import os
import secrets
import socket
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from motif.agent.core.checks import require_count, require_nonempty_text
from motif.agent.core.effects.errors import (
    EffectAlreadyRecorded,
    IllegalTransition,
    JournalUnavailable,
)
from motif.agent.core.effects.ids import GENERATION_SEPARATOR, call_run_key, generation_id
from motif.agent.core.effects.journal import EffectMeta
from motif.agent.core.effects.state import (
    DISCARDABLE_CALL_STATES,
    LEGAL_TRANSITIONS,
    UNFINISHED_STATES,
    EffectState,
    RecoveryMode,
)
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.runs import forking
from motif.agent.ext import forked_connections
from motif.agent.sdk.errors import install_hint

MODULE = "ext/storage/postgres.py"
INSTALL_HINT = install_hint("postgres")
DEFAULT_LEASE_SECONDS = 30.0
DEFAULT_MAX_LISTED = 1000
DEFAULT_CONNECT_TIMEOUT_SECONDS = 5
OWNER_TOKEN_BYTES = 8

try:
    import psycopg
except ImportError as error:
    raise ImportError(f"{MODULE}: psycopg: package is not installed; {INSTALL_HINT}") from error

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS agent_effects (
    effect_id text PRIMARY KEY,
    route_kind text NOT NULL,
    route_resource text NOT NULL,
    route_action text NOT NULL,
    payload_digest text NOT NULL,
    recovery text NOT NULL,
    state text NOT NULL,
    steps integer NOT NULL,
    owner_id text,
    lease_until timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS agent_effects_unfinished
    ON agent_effects (state, lease_until) WHERE owner_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS agent_effect_transitions (
    effect_id text NOT NULL REFERENCES agent_effects (effect_id),
    step integer NOT NULL,
    state text NOT NULL,
    owner_id text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (effect_id, step)
);
ALTER TABLE agent_effects ADD COLUMN IF NOT EXISTS dispatch_deadline timestamptz;
"""
UNFINISHED_VALUES = sorted(state.value for state in UNFINISHED_STATES)
DISCARDABLE_VALUES = sorted(state.value for state in DISCARDABLE_CALL_STATES)
SETTLED_CALLS_SQL = (
    "SELECT effect_id FROM agent_effects WHERE effect_id = ANY(%s)"
    " AND state = ANY(%s) AND position(%s in effect_id) = 0"
    " AND NOT EXISTS (SELECT 1 FROM agent_effects AS later"
    " WHERE later.effect_id = agent_effects.effect_id || %s)"
    " FOR UPDATE"
)


def generated_owner_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(OWNER_TOKEN_BYTES)}"


def create_schema(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(SCHEMA_SQL)


def _stored_state(value: Any) -> EffectState:
    try:
        return EffectState(value)
    except ValueError as error:
        raise JournalUnavailable(
            f"{MODULE}: stored record: state is not one this version knows"
        ) from error


def _milliseconds(seconds: float) -> int:
    return max(1, int(seconds * 1000))


class PostgresEffectJournal:
    blocking = True
    durable = True
    process_local = False

    def __init__(
        self,
        dsn: str,
        *,
        owner_id: str | None = None,
        lease_seconds: float = DEFAULT_LEASE_SECONDS,
        max_listed: int = DEFAULT_MAX_LISTED,
        connect_timeout_seconds: int = DEFAULT_CONNECT_TIMEOUT_SECONDS,
        renew_interval_seconds: float | None = None,
        max_dispatch_seconds: float | None = None,
        statement_timeout_seconds: float | None = None,
    ) -> None:
        """Lock waits stop at the renew interval, and statements too unless given their own."""
        if owner_id is not None:
            require_nonempty_text(MODULE, "owner_id", owner_id)
        if lease_seconds <= 0:
            raise ValueError(f"{MODULE}: lease_seconds: must be positive")
        renew_interval = (
            lease_seconds / 3 if renew_interval_seconds is None else renew_interval_seconds
        )
        if not 0 < renew_interval < lease_seconds:
            raise ValueError(
                f"{MODULE}: renew_interval_seconds: must be positive and below lease_seconds"
            )
        statement_timeout = (
            renew_interval if statement_timeout_seconds is None else statement_timeout_seconds
        )
        if statement_timeout <= 0:
            raise ValueError(f"{MODULE}: statement_timeout_seconds: must be positive")
        require_count(MODULE, "max_listed", max_listed, at_least=1)
        if max_dispatch_seconds is not None and max_dispatch_seconds <= 0:
            raise ValueError(f"{MODULE}: max_dispatch_seconds: must be positive")
        self.max_dispatch_seconds = (
            lease_seconds if max_dispatch_seconds is None else max_dispatch_seconds
        )
        self._dsn = dsn
        self._owner_generated = owner_id is None
        self._owner_id = generated_owner_id() if owner_id is None else owner_id
        self._lease_seconds = lease_seconds
        self._max_listed = max_listed
        self._connect_timeout_seconds = connect_timeout_seconds
        self._renew_interval = renew_interval
        self._statement_timeout = statement_timeout
        self._lock = threading.Lock()
        self._renewal_lock = threading.Lock()
        self._renewer: threading.Thread | None = None
        self._renewal_stop = threading.Event()
        self._connection: psycopg.Connection[Any] | None = None
        self._closed = False
        self._held: set[str] = set()
        self._held_lock = threading.Lock()
        self._call_ids: dict[str, set[str]] = {}
        forking.track_across_fork(self)

    @property
    def owner_id(self) -> str:
        return self._owner_id

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        kind, resource, action = meta.route

        def write(cursor: psycopg.Cursor[Any]) -> None:
            cursor.execute(
                "INSERT INTO agent_effects (effect_id, route_kind, route_resource, route_action,"
                " payload_digest, recovery, state, steps, owner_id, lease_until)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, 1, %s,"
                " now() + make_interval(secs => %s))"
                " ON CONFLICT (effect_id) DO NOTHING",
                (
                    effect_id,
                    str(kind.value),
                    resource,
                    action,
                    meta.payload_digest,
                    meta.recovery.value,
                    EffectState.INTENT_RECORDED.value,
                    self._owner_id,
                    self._lease_seconds,
                ),
            )
            if cursor.rowcount != 1:
                raise EffectAlreadyRecorded(effect_id, module=MODULE)
            self._record_step(cursor, effect_id, 1, EffectState.INTENT_RECORDED)

        self._transaction(write)
        self._hold(effect_id, unfinished=True)
        run_key = call_run_key(effect_id)
        if run_key is not None:
            with self._held_lock:
                self._call_ids.setdefault(run_key, set()).add(effect_id)
        self._keep_leases_renewed()

    def append(self, effect_id: str, state: EffectState) -> None:
        def write(cursor: psycopg.Cursor[Any]) -> None:
            cursor.execute(
                "SELECT state, steps, owner_id, lease_until > now() FROM agent_effects"
                " WHERE effect_id = %s FOR UPDATE",
                (effect_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise KeyError(effect_id)
            current, steps, holder, leased = _stored_state(row[0]), int(row[1]), row[2], row[3]
            if state not in LEGAL_TRANSITIONS[current]:
                raise IllegalTransition(
                    f"{MODULE}: effect: '{effect_id}' cannot go from {current} to {state}"
                )
            if holder not in (None, self._owner_id) and leased:
                raise IllegalTransition(
                    f"{MODULE}: effect: '{effect_id}' is held by {holder} until its lease ends"
                )
            unfinished = state in UNFINISHED_STATES
            dispatched = state is EffectState.DISPATCHED
            cursor.execute(
                "UPDATE agent_effects SET state = %s, steps = %s, owner_id = %s,"
                " lease_until = CASE WHEN %s THEN now() + make_interval(secs => %s) END,"
                " dispatch_deadline = CASE WHEN %s THEN now() + make_interval(secs => %s)"
                " ELSE dispatch_deadline END,"
                " updated_at = now() WHERE effect_id = %s",
                (
                    state.value,
                    steps + 1,
                    self._owner_id if unfinished else None,
                    unfinished,
                    self._lease_seconds,
                    dispatched,
                    self.max_dispatch_seconds,
                    effect_id,
                ),
            )
            self._record_step(cursor, effect_id, steps + 1, state)

        try:
            self._transaction(write)
        except JournalUnavailable:
            self._hold(effect_id, unfinished=False)
            raise
        self._hold(effect_id, unfinished=state in UNFINISHED_STATES)
        if state in UNFINISHED_STATES:
            self._keep_leases_renewed()

    def state_of(self, effect_id: str) -> EffectState | None:
        row = self._one("SELECT state FROM agent_effects WHERE effect_id = %s", (effect_id,))
        return None if row is None else _stored_state(row[0])

    def meta_of(self, effect_id: str) -> EffectMeta:
        row = self._one(
            "SELECT route_kind, route_resource, route_action, payload_digest, recovery"
            " FROM agent_effects WHERE effect_id = %s",
            (effect_id,),
        )
        if row is None:
            raise KeyError(effect_id)
        try:
            route = (OperationKind(row[0]), str(row[1]), str(row[2]))
            return EffectMeta(route, str(row[3]), RecoveryMode(row[4]))
        except ValueError as error:
            raise JournalUnavailable(
                f"{MODULE}: stored record: route kind or recovery mode is not one this "
                "version knows"
            ) from error

    def history(self, effect_id: str) -> tuple[EffectState, ...]:
        rows = self._all(
            "SELECT state FROM agent_effect_transitions WHERE effect_id = %s ORDER BY step",
            (effect_id,),
        )
        if not rows:
            raise KeyError(effect_id)
        return tuple(_stored_state(row[0]) for row in rows)

    def unfinished(self) -> tuple[str, ...]:
        rows = self._all(
            "SELECT effect_id FROM agent_effects WHERE state = ANY(%s)"
            " AND (lease_until IS NULL OR lease_until <= now())"
            " AND (dispatch_deadline IS NULL OR dispatch_deadline <= now())"
            " ORDER BY effect_id LIMIT %s",
            (UNFINISHED_VALUES, self._max_listed),
        )
        return tuple(str(row[0]) for row in rows)

    def discard_settled_calls(self, run_key: str) -> int:
        """Delete settled per-call effects begun here for ``run_key``; a retry keeps its chain."""
        with self._held_lock:
            begun = sorted(self._call_ids.pop(run_key, ()))
        if not begun:
            return 0
        later = generation_id("", 1)

        def write(cursor: psycopg.Cursor[Any]) -> int:
            cursor.execute(
                SETTLED_CALLS_SQL, (begun, DISCARDABLE_VALUES, GENERATION_SEPARATOR, later)
            )
            settled = [str(row[0]) for row in cursor.fetchall()]
            if not settled:
                return 0
            cursor.execute(
                "DELETE FROM agent_effect_transitions WHERE effect_id = ANY(%s)", (settled,)
            )
            cursor.execute("DELETE FROM agent_effects WHERE effect_id = ANY(%s)", (settled,))
            return int(cursor.rowcount)

        try:
            return self._transaction(write)
        except JournalUnavailable as error:
            # Why: the run has ended either way; records left behind are only extra rows.
            logging.getLogger(__name__).warning(
                "%s: discard_settled_calls: kept the records of '%s': %s", MODULE, run_key, error
            )
            return 0

    def dispatch_settled(self, effect_id: str) -> bool:
        row = self._one(
            "SELECT dispatch_deadline IS NULL OR dispatch_deadline <= now()"
            " FROM agent_effects WHERE effect_id = %s",
            (effect_id,),
        )
        if row is None:
            raise KeyError(effect_id)
        return bool(row[0])

    def renew_leases(self) -> int:
        with self._held_lock:
            held = sorted(self._held)
        if not held:
            return 0

        def write(cursor: psycopg.Cursor[Any]) -> int:
            cursor.execute(
                "UPDATE agent_effects SET lease_until = now() + make_interval(secs => %s)"
                " WHERE owner_id = %s AND state = ANY(%s) AND effect_id = ANY(%s)",
                (self._lease_seconds, self._owner_id, UNFINISHED_VALUES, held),
            )
            return int(cursor.rowcount)

        return self._transaction(write)

    def before_fork(self) -> None:
        return

    def after_fork_in_parent(self) -> None:
        return

    def after_fork_in_child(self) -> None:
        if self._connection is not None:
            forked_connections.park(self._connection)
        self._connection = None
        self._lock = threading.Lock()
        self._renewal_lock = threading.Lock()
        self._held_lock = threading.Lock()
        self._renewer = None
        self._renewal_stop = threading.Event()
        self._held = set()
        self._call_ids = {}
        if self._owner_generated:
            self._owner_id = generated_owner_id()

    def _hold(self, effect_id: str, *, unfinished: bool) -> None:
        with self._held_lock:
            if unfinished:
                self._held.add(effect_id)
            else:
                self._held.discard(effect_id)

    @property
    def renewing_leases(self) -> bool:
        return self._renewer is not None

    def close(self) -> None:
        with self._renewal_lock:
            renewer, self._renewer = self._renewer, None
            self._renewal_stop.set()
        if renewer is not None and renewer is not threading.current_thread():
            renewer.join()
        with self._lock:
            self._closed = True
            self._discard()

    def _keep_leases_renewed(self) -> None:
        with self._renewal_lock:
            if self._renewer is not None:
                return
            stop = threading.Event()
            renewer = threading.Thread(
                target=self._renew_until_idle,
                args=(stop,),
                name=f"{MODULE}: renew {self._owner_id}",
                daemon=True,
            )
            self._renewal_stop = stop
            self._renewer = renewer
            renewer.start()

    def _renew_until_idle(self, stop: threading.Event) -> None:
        while not stop.wait(self._renew_interval):
            with self._renewal_lock:
                if stop.is_set():
                    return
                try:
                    renewed = self.renew_leases()
                except JournalUnavailable as error:
                    logging.getLogger(__name__).warning(
                        "%s: renew_leases: failed: %s", MODULE, error
                    )
                    continue
                except Exception as error:  # noqa: BLE001 -- a failed renewal is logged and retried, never ends the thread
                    logging.getLogger(__name__).warning(
                        "%s: renew_leases: failed: %s", MODULE, type(error).__name__
                    )
                    continue
                if renewed == 0:
                    self._renewer = None
                    return

    def _record_step(
        self, cursor: psycopg.Cursor[Any], effect_id: str, step: int, state: EffectState
    ) -> None:
        cursor.execute(
            "INSERT INTO agent_effect_transitions (effect_id, step, state, owner_id)"
            " VALUES (%s, %s, %s, %s)",
            (effect_id, step, state.value, self._owner_id),
        )

    def _one(self, query: str, parameters: tuple[Any, ...]) -> Any:
        def read(cursor: psycopg.Cursor[Any]) -> Any:
            cursor.execute(query, parameters)
            return cursor.fetchone()

        return self._transaction(read)

    def _all(self, query: str, parameters: tuple[Any, ...]) -> list[Any]:
        def read(cursor: psycopg.Cursor[Any]) -> list[Any]:
            cursor.execute(query, parameters)
            return cursor.fetchall()

        return self._transaction(read)

    def _transaction[Result](self, work: Callable[[psycopg.Cursor[Any]], Result]) -> Result:
        with self._lock:
            try:
                with self._cursor() as cursor:
                    return work(cursor)
            except psycopg.errors.UndefinedColumn as error:
                self._discard()
                raise JournalUnavailable(
                    f"{MODULE}: schema: the agent_effects table predates dispatch_deadline; "
                    "run create_schema(dsn) once to add it"
                ) from error
            except psycopg.Error as error:
                self._discard()
                raise JournalUnavailable(
                    f"{MODULE}: transaction: {type(error).__name__}"
                ) from error

    @contextmanager
    def _cursor(self) -> Iterator[psycopg.Cursor[Any]]:
        connection = self._connected()
        with connection.transaction(), connection.cursor() as cursor:
            yield cursor

    def _connected(self) -> "psycopg.Connection[Any]":
        if self._closed:
            raise JournalUnavailable(f"{MODULE}: journal: closed; open a new one")
        if self._connection is None or self._connection.closed:
            connection = psycopg.connect(
                self._dsn, autocommit=True, connect_timeout=self._connect_timeout_seconds
            )
            try:
                connection.execute(f"SET lock_timeout = {_milliseconds(self._renew_interval)}")
                connection.execute(
                    f"SET statement_timeout = {_milliseconds(self._statement_timeout)}"
                )
            except BaseException:
                connection.close()
                raise
            self._connection = connection
        return self._connection

    def _discard(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = None


__all__ = ["SCHEMA_SQL", "PostgresEffectJournal", "create_schema", "generated_owner_id"]
