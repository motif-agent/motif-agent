from dataclasses import dataclass, field

from motif.agent.core.receipt import Receipt
from motif.agent.core.release import ReleaseResult

AGENT_UNIT_ATTRIBUTES = {"unit": "agent"}


@dataclass
class InvocationScope:
    last_release: ReleaseResult | None = None
    stack: tuple[str, ...] = ()
    calls_agents: frozenset[str] | None = None
    delegates_to: frozenset[str] | None = None
    last_subject: str | None = None
    issued: list[Receipt] = field(default_factory=list)
    adopted: list[Receipt] = field(default_factory=list)
    stale: list[Receipt] = field(default_factory=list)
