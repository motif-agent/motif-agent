from dataclasses import dataclass

from motif.agent.core.kernel import DEFAULT_MAX_OUTSTANDING_PERMITS
from motif.agent.core.receipt import DEFAULT_MAX_EVIDENCE_RECORDS
from motif.agent.sdk.errors import SdkError

DEFAULT_MAX_OPEN_RUNS = 1024
DEFAULT_MAX_SUSPENDED_RUNS = 1024

DEFAULT_CLOSING_SECONDS = 30.0


@dataclass(frozen=True)
class RuntimeLimits:
    max_open_runs: int = DEFAULT_MAX_OPEN_RUNS
    max_suspended_runs: int = DEFAULT_MAX_SUSPENDED_RUNS
    max_outstanding_permits: int = DEFAULT_MAX_OUTSTANDING_PERMITS
    max_evidence_records: int = DEFAULT_MAX_EVIDENCE_RECORDS

    def __post_init__(self) -> None:
        if self.max_open_runs < 1:
            raise SdkError("sdk/limits.py: max_open_runs: must be at least 1")
        if self.max_suspended_runs < 1:
            raise SdkError("sdk/limits.py: max_suspended_runs: must be at least 1")


DEFAULT_LIMITS = RuntimeLimits()
