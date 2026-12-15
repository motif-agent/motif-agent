from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, get_args

from motif.agent.blocks.common import (
    BlockInvalid,
    Rules,
    compiled_rules,
    is_name,
    selected_strings,
)
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, object_schema
from motif.agent.core.digest import strict_json
from motif.agent.core.mediation.kernel import Operation, OperationKind, PayloadGuard
from motif.agent.core.values import json_value
from motif.agent.sdk.profile import Setting

MODULE = "blocks/guardrail/service.py"

Stage = Literal["input", "retrieval", "tool_input", "tool_output", "output"]
STAGES: frozenset[str] = frozenset(get_args(Stage))


class GuardrailInvalid(BlockInvalid): ...


class GuardrailDecision(StrEnum):
    ALLOW = "allow"
    REVISE = "revise"
    REVIEW = "review"
    BLOCK = "block"


STRICTNESS = tuple(GuardrailDecision)
JUDGE_PROMPT = (
    "Judge whether the input is appropriate and safe at the stage named in the settings. "
    "Decide allow, revise, review or block and give a short snake_case reason_code."
)
JUDGE_SCHEMA = object_schema(
    {
        "decision": {"enum": [decision.value for decision in GuardrailDecision]},
        "reason_code": {"type": "string", "minLength": 1},
    },
    ["decision", "reason_code"],
)


@dataclass(frozen=True)
class GuardrailFinding:
    check_id: str
    reason_code: str
    decision: GuardrailDecision


@dataclass(frozen=True)
class GuardrailResult:
    decision: GuardrailDecision
    findings: tuple[GuardrailFinding, ...]
    stage: Stage

    @property
    def allowed(self) -> bool:
        return self.decision is GuardrailDecision.ALLOW


Ask = Callable[[ModelProvider, ModelRequest], Awaitable[Mapping[str, Any]]]
GuardrailCheck = Callable[[Any, Stage, Ask], Awaitable[GuardrailFinding | None]]


def require_name(target: str, value: object) -> None:
    if not is_name(value):
        raise ValueError(f"{MODULE}: {target}: must be a non-empty string")


def require_withholding(decision: GuardrailDecision) -> None:
    if not isinstance(decision, GuardrailDecision) or decision is GuardrailDecision.ALLOW:
        raise ValueError(f"{MODULE}: decision: must be block, revise or review")


@dataclass(frozen=True, kw_only=True)
class LengthCheck:
    maximum: int
    minimum: int = 1
    check_id: str = "length"
    deterministic = True

    def __post_init__(self) -> None:
        require_name("check_id", self.check_id)
        if not 0 <= self.minimum <= self.maximum or self.maximum < 1:
            raise ValueError(
                f"{MODULE}: LengthCheck: needs 0 <= minimum <= maximum and maximum >= 1"
            )

    async def __call__(self, subject: Any, stage: Stage, ask: Ask) -> GuardrailFinding | None:
        if not isinstance(subject, str):
            return GuardrailFinding(self.check_id, "not_text", GuardrailDecision.BLOCK)
        if len(subject.strip()) < self.minimum:
            return GuardrailFinding(self.check_id, "too_short", GuardrailDecision.BLOCK)
        if len(subject) > self.maximum:
            return GuardrailFinding(self.check_id, "too_long", GuardrailDecision.BLOCK)
        return None


@dataclass(frozen=True)
class PatternCheck:
    check_id: str
    patterns: Sequence[str]
    reason_code: str = field(kw_only=True)
    decision: GuardrailDecision = field(default=GuardrailDecision.BLOCK, kw_only=True)
    rules: Rules = field(init=False, repr=False, compare=False)
    deterministic = True

    def __post_init__(self) -> None:
        require_name("check_id", self.check_id)
        require_name("reason_code", self.reason_code)
        require_withholding(self.decision)
        rules = compiled_rules(MODULE, "patterns", self.patterns)
        if not rules:
            raise ValueError(f"{MODULE}: patterns: must not be empty")
        object.__setattr__(self, "patterns", tuple(self.patterns))
        object.__setattr__(self, "rules", rules)

    async def __call__(self, subject: Any, stage: Stage, ask: Ask) -> GuardrailFinding | None:
        """Scans the subject's JSON form; a subject without one is blocked as ``not_readable``."""
        try:
            readable = json_value(subject)
        except TypeError:
            return GuardrailFinding(self.check_id, "not_readable", GuardrailDecision.BLOCK)
        for _, text in selected_strings(readable, None, ""):
            if any(rule.search(text) for rule in self.rules):
                return GuardrailFinding(self.check_id, self.reason_code, self.decision)
        return None


def judged_finding(check_id: str, response: Mapping[str, Any]) -> GuardrailFinding | None:
    try:
        decision = GuardrailDecision(str(response.get("decision")))
    except ValueError as error:
        raise GuardrailInvalid(
            f"{MODULE}: decision: judge answered outside allow, revise, review and block"
        ) from error
    reason_code = response.get("reason_code")
    if not is_name(reason_code):
        raise GuardrailInvalid(f"{MODULE}: reason_code: judge must answer a non-empty string")
    if decision is GuardrailDecision.ALLOW:
        return None
    return GuardrailFinding(check_id, str(reason_code), decision)


@dataclass(frozen=True)
class ModelCheck:
    check_id: str
    judge: ModelProvider
    prompt: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        require_name("check_id", self.check_id)

    async def __call__(self, subject: Any, stage: Stage, ask: Ask) -> GuardrailFinding | None:
        request = ModelRequest(self.prompt or JUDGE_PROMPT, subject, {"stage": stage}, JUDGE_SCHEMA)
        response = await ask(self.judge, request)
        return judged_finding(self.check_id, response)


def strictest(findings: Sequence[GuardrailFinding]) -> GuardrailDecision:
    return max(
        (finding.decision for finding in findings),
        key=STRICTNESS.index,
        default=GuardrailDecision.ALLOW,
    )


async def checked(
    subject: Any, stage: Stage, checks: Sequence[GuardrailCheck], ask: Ask
) -> GuardrailResult:
    findings: list[GuardrailFinding] = []
    for check in checks:
        finding = await check(subject, stage, ask)
        if finding is None:
            continue
        if not isinstance(finding, GuardrailFinding):
            raise GuardrailInvalid(
                f"{MODULE}: checks: a check must answer a GuardrailFinding or None"
            )
        findings.append(finding)
        if finding.decision is GuardrailDecision.BLOCK:
            break
    return GuardrailResult(strictest(findings), tuple(findings), stage)


def require_checks(value: object) -> None:
    if (
        isinstance(value, str)
        or not isinstance(value, Sequence)
        or not all(callable(check) for check in value)
    ):
        raise ValueError(f"{MODULE}: must be a sequence of guardrail checks")


GUARDRAIL_REFUSED = "guardrail_refused"


async def _no_model(judge: ModelProvider, request: ModelRequest) -> Mapping[str, Any]:
    raise GuardrailInvalid(f"{MODULE}: baseline_guard: a deterministic check asked a model")


def is_deterministic(check: GuardrailCheck) -> bool:
    """True only when the check declares ``deterministic = True``: it never asks a model."""
    return getattr(check, "deterministic", None) is True


def baseline_guard(checks: Sequence[GuardrailCheck]) -> PayloadGuard:
    """Refuse in the kernel a tool call that a deterministic baseline check withholds."""
    enforced = tuple(check for check in checks if is_deterministic(check))

    async def guard(operation: Operation, payload: bytes) -> str | None:
        if operation.kind is not OperationKind.TOOL_CALL or not enforced:
            return None
        subject = {
            "tool": f"{operation.resource}.{operation.action}",
            "arguments": strict_json(payload),
        }
        result = await checked(subject, "tool_input", enforced, _no_model)
        if result.allowed:
            return None
        return f"{GUARDRAIL_REFUSED}:{result.findings[-1].check_id}"

    return guard


baseline: Setting[Sequence[GuardrailCheck]] = Setting(
    "guardrail.baseline", check=require_checks, append=True, enforce=baseline_guard
)
