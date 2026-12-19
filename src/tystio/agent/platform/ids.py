import itertools
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

type IdSource = Callable[[], str]

COUNTER_WIDTH = 4


def random_id() -> str:
    """A fresh random identifier of 32 hex digits; the one place that makes one."""
    return uuid.uuid4().hex


_SOURCE: ContextVar[IdSource] = ContextVar("tystio_id_source", default=random_id)


def new_id() -> str:
    """An identifier for a run, operation, event or request; never a secret, use ``secrets``."""
    return _SOURCE.get()()


class CountingIds:
    """Identifiers ``<prefix>0001``, ``<prefix>0002`` and on, for tests and repeatable runs."""

    def __init__(self, *, prefix: str = "id") -> None:
        self._prefix = prefix
        self._numbers = itertools.count(1)
        self._lock = threading.Lock()

    def __call__(self) -> str:
        with self._lock:
            number = next(self._numbers)
        return f"{self._prefix}{number:0{COUNTER_WIDTH}d}"


@contextmanager
def ids_from(source: IdSource) -> Iterator[None]:
    """Make ``new_id`` use ``source`` inside the block, in this context and tasks started in it."""
    token = _SOURCE.set(source)
    try:
        yield
    finally:
        _SOURCE.reset(token)


__all__ = ["CountingIds", "IdSource", "ids_from", "new_id", "random_id"]
