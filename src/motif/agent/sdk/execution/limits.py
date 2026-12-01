from dataclasses import dataclass

from motif.agent.core.assurance.receipt import DEFAULT_MAX_EVIDENCE_RECORDS
from motif.agent.core.mediation.kernel import DEFAULT_MAX_OUTSTANDING_PERMITS
from motif.agent.sdk.errors import SdkError

DEFAULT_MAX_OPEN_RUNS = 1024
DEFAULT_MAX_SUSPENDED_RUNS = 1024
DEFAULT_MAX_AGENT_DEPTH = 200
DEFAULT_MAX_PARALLEL_VERIFICATIONS = 8
DEFAULT_MAX_VERIFICATIONS_IN_FLIGHT = 64

DEFAULT_CLOSING_SECONDS = 30.0


@dataclass(frozen=True)
class RuntimeLimits:
    max_open_runs: int = DEFAULT_MAX_OPEN_RUNS
    max_suspended_runs: int = DEFAULT_MAX_SUSPENDED_RUNS
    max_outstanding_permits: int = DEFAULT_MAX_OUTSTANDING_PERMITS
    max_evidence_records: int = DEFAULT_MAX_EVIDENCE_RECORDS
    max_agent_depth: int = DEFAULT_MAX_AGENT_DEPTH
    max_parallel_verifications: int = DEFAULT_MAX_PARALLEL_VERIFICATIONS
    max_verifications_in_flight: int = DEFAULT_MAX_VERIFICATIONS_IN_FLIGHT

    def __post_init__(self) -> None:
        if self.max_open_runs < 1:
            raise SdkError("sdk/execution/limits.py: max_open_runs: must be at least 1")
        if self.max_suspended_runs < 1:
            raise SdkError("sdk/execution/limits.py: max_suspended_runs: must be at least 1")
        if self.max_agent_depth < 1:
            raise SdkError("sdk/execution/limits.py: max_agent_depth: must be at least 1")
        if self.max_parallel_verifications < 1:
            raise SdkError(
                "sdk/execution/limits.py: max_parallel_verifications: must be at least 1"
            )
        if self.max_verifications_in_flight < 1:
            raise SdkError(
                "sdk/execution/limits.py: max_verifications_in_flight: must be at least 1"
            )


DEFAULT_LIMITS = RuntimeLimits()
