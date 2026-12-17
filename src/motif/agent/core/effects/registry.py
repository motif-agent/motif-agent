import threading
import weakref
from collections import Counter
from typing import Any

MODULE = "core/effects/registry.py"

_IN_FLIGHT: "weakref.WeakKeyDictionary[Any, Counter[str]]" = weakref.WeakKeyDictionary()
_IN_FLIGHT_LOCK = threading.Lock()


def in_flight_for(journal: object) -> "Counter[str]":
    """The process-wide count of calls holding each effect id of ``journal``."""
    with _IN_FLIGHT_LOCK:
        try:
            return _IN_FLIGHT.setdefault(journal, Counter())
        except TypeError:
            raise TypeError(
                f"{MODULE}: in_flight_for: journal must support weak references"
            ) from None


__all__ = ["in_flight_for"]
