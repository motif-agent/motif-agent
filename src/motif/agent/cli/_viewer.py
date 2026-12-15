"""The command line's viewer-backed parts, loaded only by the commands that need them."""

from collections.abc import Callable
from types import MappingProxyType
from typing import Any

import motif.agent.ext.viewer  # noqa: F401 -- names the 'viewer' extra when it is missing
from motif.agent.devtools.manifest import build_manifest
from motif.agent.ext.analysis.analyzer import (
    AnalysisConfiguration,
    AnalysisReport,
    AnalysisStatus,
    check,
)
from motif.agent.ext.analysis.facts import facts_of
from motif.viewer.schema import (
    RUN_RESPONSE_FIELDS,
    RunContractError,
    validate_run_request,
    validate_run_response,
)
from motif.viewer.server import (
    LOOPBACK_NAMES,
    ManifestSource,
    RunCommand,
    make_server,
    viewer_url,
)

STATIC_OUTCOMES = MappingProxyType(
    {
        AnalysisStatus.VIOLATION: "error",
        AnalysisStatus.UNRESOLVED: "unknown",
        AnalysisStatus.DEFERRED: "warning",
        AnalysisStatus.PROVEN: "ok",
    }
)


def analyze(
    agent: Callable[..., Any], configuration: AnalysisConfiguration, *, requires_release: bool
) -> AnalysisReport:
    """The static diagnosis of one agent; it is advice for development, not a runtime proof."""
    return check(facts_of(agent), configuration, requires_release=requires_release)


def static_record(report: AnalysisReport) -> dict[str, Any]:
    return {
        "agent": report.agent_name,
        "overall": STATIC_OUTCOMES[report.overall()],
        "findings": [
            {
                "outcome": STATIC_OUTCOMES[finding.status],
                "status": finding.status.value,
                "code": finding.code,
                "location": finding.location.render(),
                "message": finding.message,
            }
            for finding in report.findings
        ],
    }


def has_violation(report: AnalysisReport) -> bool:
    return bool(report.with_status(AnalysisStatus.VIOLATION))


__all__ = [
    "STATIC_OUTCOMES",
    "analyze",
    "has_violation",
    "static_record",
    "LOOPBACK_NAMES",
    "RUN_RESPONSE_FIELDS",
    "ManifestSource",
    "RunCommand",
    "RunContractError",
    "build_manifest",
    "make_server",
    "validate_run_request",
    "validate_run_response",
    "viewer_url",
]
