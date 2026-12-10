from collections.abc import Collection, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from motif.agent.core.mediation.kernel import Route
from motif.agent.ext.analysis.facts import (
    AWAITABLE_FACT_KINDS,
    CORE_CONTEXT_METHODS,
    DECLARED_API_METHODS,
    FOLLOWED_HELPER_DEPTH,
    ROUTE_FACT_KINDS,
    AgentFacts,
    CallFact,
    FactKind,
    SourceLocation,
)

MODULE = "ext/analysis/analyzer.py"

_UNDERSTOOD_NAMES = CORE_CONTEXT_METHODS
UNDERSTOOD_CALLS_TEXT = f"{', '.join(_UNDERSTOOD_NAMES[:-1])} and {_UNDERSTOOD_NAMES[-1]}"

ANALYSIS_ASSUMPTIONS = (
    f"{MODULE}: scope: only calls on the first parameter of the agent function are understood",
    f"{MODULE}: scope: understood calls are {UNDERSTOOD_CALLS_TEXT}; "
    "read and reading run_id are ignored",
    f"{MODULE}: await: only a call that is the direct operand of await counts as executed",
    f"{MODULE}: variables: a call assigned to a name exactly once and used exactly "
    "once, "
    "by await or as a parallel argument, counts as executed; lists, tuples and comprehensions "
    "assigned the same way are followed through a starred parallel argument",
    f"{MODULE}: arguments: string literals, module-level string constants and "
    "OperationKind members are resolved",
    f"{MODULE}: paths: branches and loops are not modelled, every call is treated as reachable",
    f"{MODULE}: helpers: module-level functions receiving the context are followed "
    f"to depth {FOLLOWED_HELPER_DEPTH}",
    f"{MODULE}: escapes: any other use of the context is recorded as unresolved",
    f"{MODULE}: declared API: {', '.join(DECLARED_API_METHODS)} are understood "
    "when their "
    "target is a registered tool, an agent or a literal model name that resolves statically; "
    "parallel runs the calls and lambdas it is given; a direct call of an agent with the "
    "context is recorded as agent_call and stays in the same run, delegate opens a child run",
    f"{MODULE}: runtime: static results do not replace runtime enforcement",
)


class AnalysisStatus(StrEnum):
    PROVEN = "proven"
    DEFERRED = "deferred"
    VIOLATION = "violation"
    UNRESOLVED = "unresolved"


SEVERITY_ORDER = (
    AnalysisStatus.VIOLATION,
    AnalysisStatus.UNRESOLVED,
    AnalysisStatus.DEFERRED,
    AnalysisStatus.PROVEN,
)


class DimensionRegistryView(Protocol):
    def require_known(self, dimension_ids: Iterable[str]) -> None: ...


class AnalysisConfiguration(Protocol):
    @property
    def verifier_dimensions(self) -> Collection[str]: ...

    @property
    def required_dimensions(self) -> Collection[str]: ...

    @property
    def registered_routes(self) -> Collection[Route]: ...

    @property
    def registry(self) -> DimensionRegistryView: ...


@dataclass(frozen=True)
class Finding:
    status: AnalysisStatus
    code: str
    location: SourceLocation
    message: str

    def render(self) -> str:
        return f"{self.location.render()}: {self.code}: {self.message}"


@dataclass(frozen=True)
class AnalysisReport:
    agent_name: str
    findings: tuple[Finding, ...]
    assumptions: tuple[str, ...]

    def overall(self) -> AnalysisStatus:
        if not self.findings:
            return AnalysisStatus.UNRESOLVED
        present = {finding.status for finding in self.findings}
        return next(status for status in SEVERITY_ORDER if status in present)

    def with_status(self, status: AnalysisStatus) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if finding.status is status)

    def render(self) -> str:
        lines = [f"{finding.status.value}: {finding.render()}" for finding in self.findings]
        lines.append("proven holds only under these assumptions:")
        lines.extend(f"  {assumption}" for assumption in self.assumptions)
        lines.append(f"{self.agent_name}: overall: {self.overall().value}")
        return "\n".join(lines)


def _dimension_is_registered(configuration: AnalysisConfiguration, dimension: str) -> bool:
    try:
        configuration.registry.require_known([dimension])
    except Exception:  # noqa: BLE001 -- an unreadable registry counts as not registered
        return False
    return True


def _verify_finding(fact: CallFact, configuration: AnalysisConfiguration) -> Finding:
    dimension = fact.dimension or ""
    if dimension not in configuration.verifier_dimensions:
        return Finding(
            AnalysisStatus.VIOLATION,
            "verifier_missing",
            fact.location,
            f"no verifier is registered for dimension '{dimension}'",
        )
    if not _dimension_is_registered(configuration, dimension):
        return Finding(
            AnalysisStatus.VIOLATION,
            "dimension_unregistered",
            fact.location,
            f"dimension '{dimension}' is not in the dimension registry",
        )
    return Finding(
        AnalysisStatus.PROVEN,
        "verify_registered",
        fact.location,
        f"dimension '{dimension}' has a registered verifier",
    )


def _route_finding(fact: CallFact, configuration: AnalysisConfiguration) -> Finding:
    route = fact.route
    if route is None or route not in configuration.registered_routes:
        description = f"{fact.operation_kind}/{fact.resource}/{fact.action}"
        return Finding(
            AnalysisStatus.VIOLATION,
            "route_unregistered",
            fact.location,
            f"route '{description}' is not registered and would be denied",
        )
    return Finding(
        AnalysisStatus.PROVEN,
        "route_registered",
        fact.location,
        f"route '{fact.operation_kind}/{fact.resource}/{fact.action}' is registered",
    )


def _counts(fact: CallFact) -> bool:
    return fact.awaited or fact.kind not in AWAITABLE_FACT_KINDS


def _fact_finding(fact: CallFact, configuration: AnalysisConfiguration) -> Finding | None:
    if not _counts(fact):
        return Finding(
            AnalysisStatus.VIOLATION,
            "not_awaited",
            fact.location,
            f"{fact.kind.value} call is not awaited, so it never runs",
        )
    if fact.unresolved_reason is not None:
        return Finding(
            AnalysisStatus.UNRESOLVED,
            f"unresolved_{fact.kind.value}",
            fact.location,
            fact.unresolved_reason,
        )
    if fact.kind is FactKind.VERIFY:
        return _verify_finding(fact, configuration)
    if fact.kind in ROUTE_FACT_KINDS:
        return _route_finding(fact, configuration)
    return None


def _release_findings(facts: AgentFacts, requires_release: bool) -> list[Finding]:
    releases = [fact for fact in facts.facts if fact.kind is FactKind.RELEASE and fact.awaited]
    if releases:
        return [
            Finding(
                AnalysisStatus.PROVEN,
                "release_present",
                releases[0].location,
                "a release call is present in the agent; paths are not modelled, so this does not "
                "show that every path releases",
            )
        ]
    if not requires_release:
        return [
            Finding(
                AnalysisStatus.PROVEN,
                "release_not_required",
                facts.location,
                f"agent '{facts.agent_name}' is checked without a release requirement",
            )
        ]
    if any(fact.unresolved_reason is not None for fact in facts.facts):
        return [
            Finding(
                AnalysisStatus.UNRESOLVED,
                "release_unresolved",
                facts.location,
                "no release call was found but unresolved context uses may release",
            )
        ]
    return [
        Finding(
            AnalysisStatus.VIOLATION,
            "release_missing",
            facts.location,
            f"agent '{facts.agent_name}' never calls release and bypasses egress control",
        )
    ]


def _required_dimension_findings(
    facts: AgentFacts, configuration: AnalysisConfiguration
) -> list[Finding]:
    verified = {
        fact.dimension for fact in facts.facts if fact.dimension is not None and fact.awaited
    }
    has_release = any(fact.kind is FactKind.RELEASE and fact.awaited for fact in facts.facts)
    findings: list[Finding] = []
    for dimension in sorted(configuration.required_dimensions):
        if dimension not in configuration.verifier_dimensions:
            findings.append(
                Finding(
                    AnalysisStatus.VIOLATION,
                    "required_dimension_without_verifier",
                    facts.location,
                    f"policy requires '{dimension}' but no verifier is registered",
                )
            )
        elif dimension in verified:
            findings.append(
                Finding(
                    AnalysisStatus.PROVEN,
                    "required_dimension_verified",
                    facts.location,
                    f"a verify call for policy-required '{dimension}' is present in the agent; "
                    "paths are not modelled, so this does not show that every path verifies it, "
                    "and release re-checks the requirement at runtime",
                )
            )
        elif has_release:
            findings.append(
                Finding(
                    AnalysisStatus.DEFERRED,
                    "required_dimension_deferred",
                    facts.location,
                    f"policy-required '{dimension}' is not verified in the agent; "
                    "release issues it at runtime",
                )
            )
        else:
            findings.append(
                Finding(
                    AnalysisStatus.VIOLATION,
                    "required_dimension_unenforced",
                    facts.location,
                    f"policy-required '{dimension}' is neither verified nor released",
                )
            )
    return findings


def check(
    facts: AgentFacts, configuration: AnalysisConfiguration, *, requires_release: bool = True
) -> AnalysisReport:
    findings: list[Finding] = []
    for fact in facts.facts:
        finding = _fact_finding(fact, configuration)
        if finding is not None:
            findings.append(finding)
    findings.extend(_release_findings(facts, requires_release))
    findings.extend(_required_dimension_findings(facts, configuration))
    return AnalysisReport(facts.agent_name, tuple(findings), ANALYSIS_ASSUMPTIONS)


__all__ = [
    "ANALYSIS_ASSUMPTIONS",
    "AnalysisConfiguration",
    "AnalysisReport",
    "AnalysisStatus",
    "DimensionRegistryView",
    "Finding",
    "check",
]
