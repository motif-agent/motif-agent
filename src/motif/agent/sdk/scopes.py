from dataclasses import dataclass

from motif.agent.core.release import ReleaseResult

AGENT_UNIT_ATTRIBUTES = {"unit": "agent"}


@dataclass
class InvocationScope:
    last_release: ReleaseResult | None = None
