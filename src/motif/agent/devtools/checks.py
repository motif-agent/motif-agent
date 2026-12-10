from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.sdk.agents.nodes import node_spec_of, route_text
from motif.agent.sdk.security.config import (
    ProtectionState,
    ProtectionStatus,
    SecurityPosture,
    SecurityReport,
)

MODULE = "devtools/checks.py"

if TYPE_CHECKING:
    from motif.agent.sdk.execution.runtime import Runtime

GLOBAL_KEY_SCOPE = "global"
ATTENTION = (ProtectionStatus.DISABLED, ProtectionStatus.NOT_DECLARED)


@dataclass(frozen=True)
class CheckOutcome:
    report: SecurityReport
    required: SecurityPosture | None
    problems: tuple[str, ...]
    warnings: tuple[str, ...] = ()


def attention(report: SecurityReport) -> tuple[ProtectionState, ...]:
    return tuple(state for state in report.protections if state.status in ATTENTION)


def _global_key_tools(runtime: "Runtime") -> list[str]:
    names: list[str] = []
    for tool in runtime.components.registered:
        spec = node_spec_of(tool)
        scope = getattr(getattr(tool, "tool_key", None), "scope", None)
        if scope == GLOBAL_KEY_SCOPE and spec is not None and spec.route is not None:
            names.append(route_text(spec.route))
    return sorted(names)


def runtime_warnings(runtime: "Runtime") -> tuple[str, ...]:
    tools = _global_key_tools(runtime)
    if not tools or not isinstance(runtime.effects.journal, InMemoryJournal):
        return ()
    return (
        f"{MODULE}: journal: the effect journal is in memory, so key_scope='global' "
        f"of {', '.join(tools)} holds only inside one process; with several workers or "
        "replicas each process runs the same key once. Use a journal the processes share "
        "(for example PostgresEffectJournal)",
    )


def evaluate(
    report: SecurityReport,
    required: SecurityPosture | None,
    forbid_development: bool,
    *,
    location: str,
    warnings: Sequence[str] = (),
) -> CheckOutcome:
    """Each problem starts with ``location``, the command that asked for the check."""
    problems: list[str] = []
    development = report.posture is SecurityPosture.DEVELOPMENT
    if forbid_development and development:
        problems.append(f"{location}: runtime posture is development, which is forbidden")
    if required is SecurityPosture.SECURE:
        if development:
            gaps = ", ".join(state.protection for state in attention(report)) or "none listed"
            problems.append(
                f"{location}: --posture secure: the runtime posture is development; "
                f"protections missing for secure: {gaps}"
            )
        elif report.weakened:
            disabled = ", ".join(sorted(protection for protection in report.disabled))
            problems.append(f"{location}: --posture secure: weakened protections: {disabled}")
    return CheckOutcome(report, required, tuple(problems), tuple(warnings))


def render_text(outcome: CheckOutcome) -> str:
    report = outcome.report
    lines = [
        f"posture: {report.posture}",
        f"weakened: {'yes' if report.weakened else 'no'}",
    ]
    if outcome.required is not None:
        lines.append(f"required posture: {outcome.required}")
    listed = attention(report)
    if listed:
        lines.append("protections needing attention:")
        for state in listed:
            lines.append(f"  {state.protection}: {state.status.upper()}: {state.detail}")
    else:
        lines.append("protections needing attention: none")
    if outcome.warnings:
        lines.append("warnings:")
        lines.extend(f"  {warning}" for warning in outcome.warnings)
    lines.append(f"result: {'fail' if outcome.problems else 'ok'}")
    return "\n".join(lines) + "\n"


def render_record(outcome: CheckOutcome) -> dict[str, Any]:
    report = outcome.report
    return {
        "posture": str(report.posture),
        "weakened": report.weakened,
        "required_posture": None if outcome.required is None else str(outcome.required),
        "ok": not outcome.problems,
        "problems": list(outcome.problems),
        "warnings": list(outcome.warnings),
        "protections": [
            {"protection": str(s.protection), "status": str(s.status), "detail": s.detail}
            for s in attention(report)
        ],
    }


__all__ = ["CheckOutcome", "evaluate", "render_record", "render_text", "runtime_warnings"]
