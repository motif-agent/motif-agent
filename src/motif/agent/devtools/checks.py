from dataclasses import dataclass
from typing import Any

from motif.agent.sdk.security import (
    ProtectionState,
    ProtectionStatus,
    SecurityPosture,
    SecurityReport,
)

CHECK_FAILED = 4
ATTENTION = (ProtectionStatus.DISABLED, ProtectionStatus.NOT_DECLARED)


@dataclass(frozen=True)
class CheckOutcome:
    report: SecurityReport
    required: SecurityPosture | None
    problems: tuple[str, ...]

    @property
    def exit_code(self) -> int:
        return CHECK_FAILED if self.problems else 0


def attention(report: SecurityReport) -> tuple[ProtectionState, ...]:
    return tuple(state for state in report.protections if state.status in ATTENTION)


def evaluate(
    report: SecurityReport, required: SecurityPosture | None, forbid_development: bool
) -> CheckOutcome:
    problems: list[str] = []
    development = report.posture is SecurityPosture.DEVELOPMENT
    if forbid_development and development:
        problems.append(
            "devtools/cli.py: check: runtime posture is development, which is forbidden"
        )
    if required is SecurityPosture.SECURE:
        if development:
            gaps = ", ".join(state.protection for state in attention(report)) or "none listed"
            problems.append(
                "devtools/cli.py: check: --posture secure: the runtime posture is development; "
                f"protections missing for secure: {gaps}"
            )
        elif report.weakened:
            disabled = ", ".join(sorted(protection for protection in report.disabled))
            problems.append(
                f"devtools/cli.py: check: --posture secure: weakened protections: {disabled}"
            )
    return CheckOutcome(report, required, tuple(problems))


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
        "protections": [
            {"protection": str(s.protection), "status": str(s.status), "detail": s.detail}
            for s in attention(report)
        ],
    }
