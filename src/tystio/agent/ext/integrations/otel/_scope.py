import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

from tystio.agent.ext.redaction import Redactor

if TYPE_CHECKING:
    from opentelemetry.trace import Tracer

DEFAULT_MAX_VALUE_CHARS = 4096


@dataclass(frozen=True)
class ActiveBridge:
    tracer: "Tracer"
    capture_bodies: bool
    redact: Callable[[str], str] | None = None


_ACTIVE_BRIDGE: ContextVar[ActiveBridge | None] = ContextVar(
    "agent_otel_active_bridge", default=None
)
_LIVE_POLICIES: "weakref.WeakValueDictionary[int, ActiveBridge]" = weakref.WeakValueDictionary()


def count_live_policy(active: ActiveBridge) -> None:
    """Count the bridge's body policy while it lives, for spans observed outside any bridge."""
    _LIVE_POLICIES[id(active)] = active


def current() -> ActiveBridge | None:
    return _ACTIVE_BRIDGE.get()


@contextmanager
def entered(active: ActiveBridge) -> Iterator[None]:
    token = _ACTIVE_BRIDGE.set(active)
    try:
        yield
    finally:
        _ACTIVE_BRIDGE.reset(token)


def policy_without_context() -> tuple[bool, tuple[Redactor | None, ...]]:
    policies = list(_LIVE_POLICIES.values())
    allowed = all(policy.capture_bodies for policy in policies)
    return allowed, tuple(policy.redact for policy in policies)
