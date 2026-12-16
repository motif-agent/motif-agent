from dataclasses import dataclass, field
from types import MappingProxyType
from weakref import WeakValueDictionary

from motif.agent.core.assurance.receipt import Receipt
from motif.agent.core.assurance.release import ReleaseResult

MODULE = "sdk/execution/scopes.py"

AGENT_UNIT_ATTRIBUTES = MappingProxyType({"unit": "agent"})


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


class WithheldResults:
    """Withheld results this run decided, matched by identity while the caller still holds them."""

    def __init__(self) -> None:
        self._results: WeakValueDictionary[int, ReleaseResult] = WeakValueDictionary()

    def add(self, result: ReleaseResult) -> None:
        self._results[id(result)] = result

    def __contains__(self, result: object) -> bool:
        return self._results.get(id(result)) is result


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
    released: set[str] = field(default_factory=set)


__all__ = [
    "AGENT_UNIT_ATTRIBUTES",
    "InvocationScope",
    "ReceiptShelf",
    "WithheldResults",
]
