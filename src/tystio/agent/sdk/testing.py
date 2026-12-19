import math
import time
import timeit
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.receipts import VerificationResult
from tystio.agent.ports.verification import VerificationCalls, Verifier
from tystio.agent.sdk.execution.context import Context
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from tystio.agent.sdk.execution.runtime import Runtime

MODULE = "sdk/testing.py"
GROWTH = 8
LINEAR_LIMIT = GROWTH**1.5
SMALL_TEXT = 5_000
REPEATS = 5
MIN_SECONDS = 0.005


class Scripted:
    def __init__(self, *responses: Any) -> None:
        if not responses:
            raise ValueError(f"{MODULE}: responses: at least one response is required")
        self._remaining = list(responses)
        self.requests: list[Any] = []

    async def __call__(self, request: Any) -> Any:
        self.requests.append(request)
        if len(self._remaining) == 1:
            return self._remaining[0]
        return self._remaining.pop(0)


class RecordedEvents:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def observe(self, event: AuditEvent) -> None:
        self.events.append(event)

    def types(self) -> list[AuditEventType]:
        return [event.event_type for event in self.events]


@asynccontextmanager
async def running(*providers: Any, name: str = "test", **options: Any) -> AsyncIterator[Context]:
    """Opens one run of ``Runtime.development(providers=..., **options)`` and closes both."""
    runtime = Runtime.development(providers=list(providers), **options)
    try:
        async with runtime.run(name) as ctx:
            yield ctx
    finally:
        await runtime.aclose()


class _NoCalls:
    principal = DEFAULT_PRINCIPAL

    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError(f"{MODULE}: calls: the verifier invoked {resource}.{action}")

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        raise AssertionError(f"{MODULE}: calls: the verifier looked up {resource}.{action}")


async def verified(
    verifier: Verifier,
    subject: Any,
    evidence: Sequence[Any] = (),
    *,
    calls: VerificationCalls | None = None,
) -> VerificationResult:
    """Verifies snapshots; a call out fails unless ``calls`` is given; a bare Verdict is wrapped."""
    result = await verifier.verify(
        _NoCalls() if calls is None else calls,
        snapshot_of(subject),
        tuple(snapshot_of(item) for item in evidence),
    )
    return result if isinstance(result, VerificationResult) else VerificationResult(result)


def size_growth(prepare: Callable[[int], Callable[[], object]]) -> float:
    """How many times longer the work ``prepare(GROWTH)`` returns takes than ``prepare(1)``."""
    # Why: the CPU time of this process leaves out other processes competing for the machine.
    small = timeit.Timer(prepare(1), timer=time.process_time)
    large = timeit.Timer(prepare(GROWTH), timer=time.process_time)
    number = 1
    while small.timeit(number) < MIN_SECONDS:
        number *= 2
    fastest_small = fastest_large = math.inf
    for _ in range(REPEATS):
        fastest_small = min(fastest_small, small.timeit(number))
        fastest_large = min(fastest_large, large.timeit(number))
    return fastest_large / fastest_small


def text_growth(
    read: Callable[[str], object],
    piece: str,
    *,
    prefix: str = "",
    suffix: str = "",
    small: int = SMALL_TEXT,
) -> float:
    """How many times longer ``read`` takes when ``piece`` repeats GROWTH times as often."""
    count = max(1, small // len(piece))
    return size_growth(lambda times: partial(read, prefix + piece * (count * times) + suffix))


__all__ = [
    "GROWTH",
    "LINEAR_LIMIT",
    "RecordedEvents",
    "Scripted",
    "running",
    "size_growth",
    "text_growth",
    "verified",
]
