import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from motif.agent.core.checks import require_text
from motif.agent.core.mediation.principal import (
    DEFAULT_REPLAY_MAX_ENTRIES,
    AdmitRefusal,
    replay_entry_fits,
    require_replay_limits,
)
from motif.agent.core.policy.genesis import (
    GenesisInvalid,
    StateMode,
    StatePurpose,
    open_state_log,
)
from motif.agent.core.runs.clock import Clock

CONSUME_RECORD = "consume"
CONSUME_FIELDS = frozenset({"type", "key", "run_id", "expires_at", "observed_at"})
DEFAULT_EXPIRY_SKEW = timedelta(minutes=5)


class ReplayStateLog(Protocol):
    def records(self) -> Sequence[Mapping[str, Any]]: ...

    def append(self, record: Mapping[str, Any]) -> None: ...


class ReplayStateInvalid(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"ext/replay/guard.py: state: {reason}")
        self.reason = reason


@dataclass(frozen=True)
class Consumption:
    run_id: str
    expires_at: datetime


def _aware(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError("ext/replay/guard.py: aware: timestamp has no time zone")
    return moment


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


class FileReplayGuard:
    durable = True

    def __init__(
        self,
        state_log: ReplayStateLog,
        clock: Clock,
        *,
        state_mode: StateMode,
        skew: timedelta = DEFAULT_EXPIRY_SKEW,
        expected_log_id: str | None = None,
        max_entries: int = DEFAULT_REPLAY_MAX_ENTRIES,
    ) -> None:
        require_replay_limits("ext/replay/guard.py", max_entries)
        if expected_log_id is not None and state_mode is not StateMode.RESTORE:
            raise ValueError("ext/replay/guard.py: expected_log_id: requires state_mode=restore")
        self._state_log = state_log
        self._clock = clock
        self._skew = skew
        self._state_mode = state_mode
        self._max_entries = max_entries
        self._consumed: dict[str, Consumption] = {}
        self._high_water: datetime | None = None
        self._lock = threading.Lock()
        self._failed = False
        try:
            opened = open_state_log(state_log, StatePurpose.REPLAY, state_mode, expected_log_id)
        except GenesisInvalid as error:
            raise ReplayStateInvalid(error.reason) from error
        self._state_log_id = opened.log_id
        self._restore(opened.records)

    @property
    def state_mode(self) -> StateMode:
        return self._state_mode

    @property
    def state_log_id(self) -> str:
        return self._state_log_id

    @property
    def state_anchored(self) -> bool:
        return getattr(self._state_log, "anchored", False) is True

    def _entry_refusal(self, key: str, run_id: str) -> AdmitRefusal | None:
        if self._failed:
            return AdmitRefusal.STATE_FAILED
        if not (_encodable(key) and _encodable(run_id)):
            return AdmitRefusal.UNENCODABLE
        if not replay_entry_fits(key, run_id):
            return AdmitRefusal.ENTRY_TOO_LARGE
        return None

    def admit(self, key: str, run_id: str, expires_at: datetime) -> AdmitRefusal | None:
        _aware(expires_at)
        with self._lock:
            refusal = self._entry_refusal(key, run_id)
            if refusal is not None:
                return refusal
            now = self._clock()
            high_water = self._high_water
            if high_water is not None and now < high_water - self._skew:
                return AdmitRefusal.CLOCK_REGRESSED
            observed_at = now if high_water is None or now > high_water else high_water
            self._high_water = observed_at
            consumed = self._consumed.get(key)
            if consumed is not None and self._is_live(consumed, observed_at):
                if consumed.run_id == run_id:
                    return None
                return AdmitRefusal.REPLAYED
            if consumed is None and len(self._consumed) >= self._max_entries:
                self._forget_expired(observed_at)
                if len(self._consumed) >= self._max_entries:
                    return AdmitRefusal.CAPACITY
            record = {
                "type": CONSUME_RECORD,
                "key": key,
                "run_id": run_id,
                "expires_at": expires_at.isoformat(),
                "observed_at": observed_at.isoformat(),
            }
            try:
                self._state_log.append(record)
            except Exception:  # noqa: BLE001 -- any state failure refuses admission (fails closed)
                self._failed = True
                return AdmitRefusal.STATE_FAILED
            except BaseException:
                self._failed = True
                raise
            self._consumed[key] = Consumption(run_id, expires_at)
            return None

    def _is_live(self, consumed: Consumption, now: datetime) -> bool:
        return consumed.expires_at + self._skew > now

    def _forget_expired(self, now: datetime) -> None:
        self._consumed = {
            key: consumed
            for key, consumed in self._consumed.items()
            if self._is_live(consumed, now)
        }

    def _restore(self, records: Sequence[Mapping[str, Any]]) -> None:
        for index, record in enumerate(records):
            try:
                self._restore_record(record)
            except (KeyError, TypeError, ValueError) as error:
                raise ReplayStateInvalid(f"record {index} is not restorable: {error}") from error
        if self._high_water is not None:
            self._forget_expired(self._high_water)
        if len(self._consumed) > self._max_entries:
            raise ReplayStateInvalid("live proofs in the log exceed the replay capacity")

    def _restore_record(self, record: Mapping[str, Any]) -> None:
        if record.get("type") != CONSUME_RECORD:
            raise ValueError("ext/replay/guard.py: unknown record shape")
        if set(record) == CONSUME_FIELDS - {"observed_at"}:
            raise ValueError(
                "ext/replay/guard.py: consume record has no observed_at: "
                "the log predates clock tracking"
            )
        if set(record) != CONSUME_FIELDS:
            raise ValueError("ext/replay/guard.py: unknown record shape")
        key = require_text("ext/replay/guard.py", "text", record["key"])
        if not replay_entry_fits(
            key, require_text("ext/replay/guard.py", "text", record["run_id"])
        ):
            raise ValueError(
                "ext/replay/guard.py: consume record entry exceeds the replay entry bound"
            )
        observed_at = _aware(
            datetime.fromisoformat(
                require_text("ext/replay/guard.py", "text", record["observed_at"])
            )
        )
        earlier = self._consumed.get(key)
        if earlier is not None and self._is_live(earlier, observed_at):
            raise ValueError("ext/replay/guard.py: proof consumed twice")
        if self._high_water is not None and observed_at < self._high_water:
            raise ValueError("ext/replay/guard.py: observed_at decreases along the log")
        self._high_water = observed_at
        self._consumed[key] = Consumption(
            require_text("ext/replay/guard.py", "text", record["run_id"]),
            _aware(
                datetime.fromisoformat(
                    require_text("ext/replay/guard.py", "text", record["expires_at"])
                )
            ),
        )
