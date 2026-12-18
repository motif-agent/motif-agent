from dataclasses import dataclass

from motif.agent._internal.runtime.mediation import DEFAULT_MAX_OUTSTANDING_PERMITS
from motif.agent._internal.runtime.receipts import DEFAULT_MAX_EVIDENCE_RECORDS
from motif.agent.kernel.checks import require_count
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.scopes import DEFAULT_MAX_RELEASE_RECORDS

MODULE = "sdk/execution/limits.py"

DEFAULT_MAX_OPEN_RUNS = 1024
DEFAULT_MAX_SUSPENDED_RUNS = 1024
DEFAULT_MAX_AGENT_DEPTH = 200
DEFAULT_MAX_PARALLEL_VERIFICATIONS = 8
DEFAULT_MAX_VERIFICATIONS_IN_FLIGHT = 64
DEFAULT_CLOSING_SECONDS = 30.0
COUNTED_LIMITS = (
    "max_open_runs",
    "max_suspended_runs",
    "max_agent_depth",
    "max_parallel_verifications",
    "max_verifications_in_flight",
    "max_release_records",
)


@dataclass(frozen=True)
class RuntimeLimits:
    max_open_runs: int = DEFAULT_MAX_OPEN_RUNS
    max_suspended_runs: int = DEFAULT_MAX_SUSPENDED_RUNS
    max_outstanding_permits: int = DEFAULT_MAX_OUTSTANDING_PERMITS
    max_evidence_records: int = DEFAULT_MAX_EVIDENCE_RECORDS
    max_agent_depth: int = DEFAULT_MAX_AGENT_DEPTH
    max_parallel_verifications: int = DEFAULT_MAX_PARALLEL_VERIFICATIONS
    max_verifications_in_flight: int = DEFAULT_MAX_VERIFICATIONS_IN_FLIGHT
    max_release_records: int = DEFAULT_MAX_RELEASE_RECORDS

    def __post_init__(self) -> None:
        for field in COUNTED_LIMITS:
            try:
                require_count(MODULE, field, getattr(self, field), at_least=1)
            except ValueError as invalid:
                raise SdkError(str(invalid)) from invalid


DEFAULT_LIMITS = RuntimeLimits()


__all__ = [
    "DEFAULT_CLOSING_SECONDS",
    "DEFAULT_LIMITS",
    "DEFAULT_MAX_OPEN_RUNS",
    "DEFAULT_MAX_RELEASE_RECORDS",
    "DEFAULT_MAX_SUSPENDED_RUNS",
    "RuntimeLimits",
]
