from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from types import MappingProxyType

from motif.agent.core.assurance.receipt import Receipt
from motif.agent.core.assurance.release import ReleaseResult

MODULE = "sdk/execution/scopes.py"

AGENT_UNIT_ATTRIBUTES = MappingProxyType({"unit": "agent"})
RECENT_LIMIT = 1024


class ReceiptShelf:
    def __init__(self) -> None:
        self._subjects: dict[str, dict[str, Receipt]] = {}

    def add(self, receipt: Receipt) -> None:
        self._subjects.setdefault(receipt.subject_digest, {})[receipt.tag] = receipt

    def about(self, subject_digest: str) -> list[Receipt]:
        held = self._subjects.get(subject_digest)
        return [] if held is None else list(held.values())

    def discard(self, receipt: Receipt) -> None:
        held = self._subjects.get(receipt.subject_digest)
        if held is None:
            return
        held.pop(receipt.tag, None)
        if not held:
            del self._subjects[receipt.subject_digest]


class Recent:
    """The last ``RECENT_LIMIT`` values added, matched by ``key`` (the value itself by default)."""

    def __init__(self, *, key: Callable[[object], Hashable] | None = None) -> None:
        self._key = key
        self._values: OrderedDict[Hashable, object] = OrderedDict()

    def _key_of(self, value: object) -> Hashable:
        return value if self._key is None else self._key(value)

    def add(self, value: object) -> None:
        key = self._key_of(value)
        # Why: holding the value keeps an id() key from being reused while it is remembered.
        self._values[key] = value
        self._values.move_to_end(key)
        while len(self._values) > RECENT_LIMIT:
            self._values.popitem(last=False)

    def __contains__(self, value: object) -> bool:
        return self._key_of(value) in self._values


@dataclass
class InvocationScope:
    last_release: ReleaseResult | None = None
    stack: tuple[str, ...] = ()
    calls_agents: frozenset[str] | None = None
    delegates_to: frozenset[str] | None = None
    last_subject: str | None = None
    issued: ReceiptShelf = field(default_factory=ReceiptShelf)
    adopted: ReceiptShelf = field(default_factory=ReceiptShelf)
    stale: ReceiptShelf = field(default_factory=ReceiptShelf)
    released: Recent = field(default_factory=Recent)


__all__ = [
    "AGENT_UNIT_ATTRIBUTES",
    "InvocationScope",
    "ReceiptShelf",
    "Recent",
]
