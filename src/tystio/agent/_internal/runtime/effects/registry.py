import threading
import weakref
from collections import Counter
from typing import Any

MODULE = "_internal/runtime/effects/registry.py"


class InFlightCalls:
    """The calls of this process holding each effect id of one journal, counted under a lock."""

    def __init__(self) -> None:
        self._holders: Counter[str] = Counter()
        self._lock = threading.Lock()

    def hold(self, effect_id: str) -> None:
        with self._lock:
            self._holders[effect_id] += 1

    def release(self, effect_id: str) -> None:
        with self._lock:
            self._holders[effect_id] -= 1
            if self._holders[effect_id] <= 0:
                del self._holders[effect_id]

    def holders(self, effect_id: str) -> int:
        with self._lock:
            return self._holders[effect_id]


_IN_FLIGHT: "weakref.WeakKeyDictionary[Any, InFlightCalls]" = weakref.WeakKeyDictionary()
_IN_FLIGHT_LOCK = threading.Lock()


def in_flight_for(journal: object) -> InFlightCalls:
    """The process-wide count of calls holding each effect id of ``journal``."""
    with _IN_FLIGHT_LOCK:
        try:
            return _IN_FLIGHT.setdefault(journal, InFlightCalls())
        except TypeError:
            raise TypeError(
                f"{MODULE}: in_flight_for: journal must support weak references"
            ) from None


__all__ = ["InFlightCalls", "in_flight_for"]
