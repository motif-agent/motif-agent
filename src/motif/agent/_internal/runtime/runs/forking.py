import os
import sys
import threading
import weakref
from typing import Protocol

MODULE = "_internal/runtime/runs/forking.py"
QUIESCE_SECONDS = 5.0


class ForkAware(Protocol):
    def before_fork(self) -> None: ...

    def after_fork_in_parent(self) -> None: ...

    def after_fork_in_child(self) -> None: ...


_TRACKED: "weakref.WeakSet[ForkAware]" = weakref.WeakSet()
_FORKING: list[ForkAware] = []


def track_across_fork(target: ForkAware) -> None:
    _TRACKED.add(target)


def _report(stage: str, target: ForkAware, error: BaseException) -> None:
    print(
        f"{MODULE}: {stage}: {type(target).__name__}: {error!r}",
        file=sys.stderr,
    )


def _before() -> None:
    _FORKING[:] = tuple(_TRACKED)
    for target in _FORKING:
        try:
            target.before_fork()
        except Exception as error:  # noqa: BLE001 -- a fork hook failure is reported and never stops the fork
            _report("before_fork", target, error)


def _in_parent() -> None:
    targets = tuple(_FORKING)
    _FORKING.clear()
    for target in reversed(targets):
        try:
            target.after_fork_in_parent()
        except Exception as error:  # noqa: BLE001 -- a fork hook failure is reported and never stops the fork
            _report("after_fork_in_parent", target, error)


def _in_child() -> None:
    targets = tuple(_FORKING)
    _FORKING.clear()
    for target in targets:
        try:
            target.after_fork_in_child()
        except Exception as error:  # noqa: BLE001 -- a fork hook failure is reported and never stops the fork
            _report("after_fork_in_child", target, error)


class Quiesce:
    def __init__(self) -> None:
        self._busy = threading.RLock()
        self._held = False
        self.unquiesced_forks = 0

    def __enter__(self) -> None:
        self._busy.acquire()

    def __exit__(self, *exc: object) -> None:
        self._busy.release()

    def hold_for_fork(self) -> None:
        self._held = self._busy.acquire(timeout=QUIESCE_SECONDS)
        if not self._held:
            # Why: the fork goes ahead mid-write; count it and say so, without taking a lock.
            self.unquiesced_forks += 1
            print(
                f"{MODULE}: hold_for_fork: work still running after {QUIESCE_SECONDS}s; "
                "forking without quiescing",
                file=sys.stderr,
            )

    def release_in_parent(self) -> None:
        if self._held:
            self._held = False
            self._busy.release()

    def renew_in_child(self) -> None:
        self._busy = threading.RLock()
        self._held = False


os.register_at_fork(before=_before, after_in_parent=_in_parent, after_in_child=_in_child)


__all__ = ["Quiesce", "track_across_fork"]
