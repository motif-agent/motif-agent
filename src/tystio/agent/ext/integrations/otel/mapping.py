from types import MappingProxyType

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.receipts import Verdict
from tystio.agent.kernel.release import ReleaseDecision
from tystio.agent.platform.authorization import Decision
from tystio.agent.sdk.audit.emitter import RUN_END_EVENTS, RUN_IDENTITY_ATTRIBUTE, Outcome

INSTRUMENTATION_NAME = "tystio-agent"
INITIAL_SPAN_NAME = "agent.unit"
EVENTS_COUNTER = "agent.events"
DURATION_HISTOGRAM = "agent.operation.duration"
ATTRIBUTE_PREFIX = "agent."
EVENT_ATTRIBUTE_PREFIX = "agent.attr."
UNFINISHED = "unfinished"
INPUT_ATTRIBUTE = "input.value"
OUTPUT_ATTRIBUTE = "output.value"
CALL_FAILURE_ATTRIBUTE = "agent.call.failure"
RUN_EVENTS = RUN_END_EVENTS | {AuditEventType.RUN_STARTED}
UNIT_ATTRIBUTE = "unit"
AGENT_UNIT = "agent"
DELEGATE_UNIT = "delegate"
PARENT_RUN_ATTRIBUTE = "parent_run"
CHILD_RUN_ATTRIBUTE = "child_run"
TYSTIO_PREFIX = "tystio."
TYSTIO_UNIT = f"{TYSTIO_PREFIX}unit"
TYSTIO_PARENT_RUN = f"{TYSTIO_PREFIX}parent_run"
TYSTIO_RUN_ID = f"{TYSTIO_PREFIX}run_id"
CHILD_RUN_EVENT_ATTRIBUTE = f"{EVENT_ATTRIBUTE_PREFIX}{CHILD_RUN_ATTRIBUTE}"
RUN_IDENTITY_EVENT_ATTRIBUTE = f"{EVENT_ATTRIBUTE_PREFIX}{RUN_IDENTITY_ATTRIBUTE}"
RUN_SPAN = "agent.run"
INVOKE_SPAN = "agent.invoke"
BLOCK_SPAN = "agent.block"
DELEGATE_SPAN = "agent.delegate"
OPERATION_SPAN = "agent.operation"
VERIFICATION_SPAN = "agent.verification"
BLOCK_SPAN_NAMES = MappingProxyType({AGENT_UNIT: INVOKE_SPAN, DELEGATE_UNIT: DELEGATE_SPAN})
BLOCK_UNITS = MappingProxyType(
    {INVOKE_SPAN: AGENT_UNIT, DELEGATE_SPAN: DELEGATE_UNIT, BLOCK_SPAN: "block"}
)
START_SPAN_NAMES = MappingProxyType(
    {
        AuditEventType.RUN_STARTED: RUN_SPAN,
        AuditEventType.BLOCK_STARTED: BLOCK_SPAN,
        AuditEventType.OPERATION_AUTHORIZED: OPERATION_SPAN,
    }
)
END_SPAN_NAMES = MappingProxyType(
    {
        AuditEventType.RUN_COMPLETED: RUN_SPAN,
        AuditEventType.RUN_FAILED: RUN_SPAN,
        AuditEventType.BLOCK_COMPLETED: BLOCK_SPAN,
        AuditEventType.BLOCK_FAILED: BLOCK_SPAN,
        AuditEventType.OPERATION_COMPLETED: OPERATION_SPAN,
        AuditEventType.OPERATION_FAILED: OPERATION_SPAN,
        AuditEventType.OPERATION_DENIED: OPERATION_SPAN,
        AuditEventType.VERIFICATION_COMPLETED: VERIFICATION_SPAN,
    }
)
RUN_UNIT = "run"
VERIFICATION_UNIT = "verification"
SPAN_UNITS = MappingProxyType(
    {
        RUN_SPAN: RUN_UNIT,
        OPERATION_SPAN: "operation",
        VERIFICATION_SPAN: VERIFICATION_UNIT,
    }
)
OPENED_AT_END = frozenset({AuditEventType.VERIFICATION_COMPLETED, AuditEventType.OPERATION_DENIED})
FAILED_END_EVENTS = frozenset(
    {
        AuditEventType.RUN_FAILED,
        AuditEventType.BLOCK_FAILED,
        AuditEventType.OPERATION_FAILED,
        AuditEventType.OPERATION_DENIED,
    }
)
DECISION_JUDGED_END_EVENTS = frozenset(
    {AuditEventType.RUN_COMPLETED, AuditEventType.VERIFICATION_COMPLETED}
)
SUCCESSFUL_DECISIONS = frozenset(
    {
        Verdict.PASS,
        Verdict.NOT_APPLICABLE,
        ReleaseDecision.RELEASE,
        Outcome.COMPLETED,
        Decision.APPROVED,
    }
)
SPAN_LABEL_FIELDS = MappingProxyType({BLOCK_SPAN: "node_id", INVOKE_SPAN: "node_id"})
EVENT_FIELDS = (
    "run_id",
    "operation_id",
    "parent_operation_id",
    "node_id",
    "agent_id",
    "target",
    "decision",
    "reason_code",
    "policy_version",
)


def span_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = {f"{ATTRIBUTE_PREFIX}event_type": str(event.event_type)}
    for name in EVENT_FIELDS:
        value = getattr(event, name)
        if value is not None:
            attributes[f"{ATTRIBUTE_PREFIX}{name}"] = value
    for key, value in event.attributes.items():
        attributes[f"{EVENT_ATTRIBUTE_PREFIX}{key}"] = value
    return attributes


def metric_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = {"event_type": str(event.event_type)}
    if event.decision is not None:
        attributes["decision"] = event.decision
    return attributes


def span_family(event: AuditEvent) -> str | None:
    family = START_SPAN_NAMES.get(event.event_type) or END_SPAN_NAMES.get(event.event_type)
    if family == BLOCK_SPAN:
        return BLOCK_SPAN_NAMES.get(event.attributes.get(UNIT_ATTRIBUTE, ""), BLOCK_SPAN)
    return family


def span_name(family: str, event: AuditEvent) -> str:
    if family == DELEGATE_SPAN:
        label: str | None = event.attributes.get(DELEGATE_UNIT, event.node_id)
    else:
        label = getattr(event, SPAN_LABEL_FIELDS.get(family, "target"))
    return family if label is None else f"{family} {label}"


def tystio_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = {TYSTIO_RUN_ID: event.run_id}
    family = span_family(event)
    if family is not None:
        attributes[TYSTIO_UNIT] = BLOCK_UNITS.get(family) or SPAN_UNITS[family]
    for name in ("node_id", "agent_id"):
        value = getattr(event, name)
        if value is not None:
            attributes[f"{TYSTIO_PREFIX}{name}"] = value
    parent_run = event.attributes.get(PARENT_RUN_ATTRIBUTE)
    if event.event_type is AuditEventType.RUN_STARTED and parent_run is not None:
        attributes[TYSTIO_PARENT_RUN] = parent_run
    attributes.update(_outcome_attributes(event))
    return attributes


def _outcome_attributes(event: AuditEvent) -> dict[str, str]:
    found: dict[str, str] = {}
    if event.event_type is AuditEventType.VERIFICATION_COMPLETED:
        for name in ("verifier_id", "diagnostic_codes"):
            if name in event.attributes:
                found[f"{TYSTIO_PREFIX}{name}"] = event.attributes[name]
    if event.event_type in END_SPAN_NAMES:
        if event.decision is not None:
            found[f"{TYSTIO_PREFIX}decision"] = event.decision
        if event.reason_code is not None:
            found[f"{TYSTIO_PREFIX}reason_code"] = event.reason_code
    return found


def release_attributes(event: AuditEvent) -> dict[str, str]:
    attributes = span_attributes(event)
    values = {
        "decision": event.decision,
        "reason_code": event.reason_code,
        "required_dimensions": event.attributes.get("required_dimensions"),
        "enforced": event.attributes.get("enforced"),
    }
    attributes.update({f"{TYSTIO_PREFIX}{k}": v for k, v in values.items() if v is not None})
    return attributes


def error_description(event: AuditEvent) -> str:
    if event.event_type is AuditEventType.VERIFICATION_COMPLETED:
        codes = event.attributes.get("diagnostic_codes")
        if codes:
            return codes
    return event.reason_code or event.decision or str(event.event_type)


def is_error_outcome(event: AuditEvent) -> bool:
    if event.event_type in FAILED_END_EVENTS:
        return True
    return (
        event.event_type in DECISION_JUDGED_END_EVENTS
        and event.decision is not None
        and event.decision not in SUCCESSFUL_DECISIONS
    )


__all__ = [
    "ATTRIBUTE_PREFIX",
    "CALL_FAILURE_ATTRIBUTE",
    "CHILD_RUN_EVENT_ATTRIBUTE",
    "END_SPAN_NAMES",
    "INPUT_ATTRIBUTE",
    "INSTRUMENTATION_NAME",
    "TYSTIO_PARENT_RUN",
    "TYSTIO_PREFIX",
    "TYSTIO_RUN_ID",
    "TYSTIO_UNIT",
    "OUTPUT_ATTRIBUTE",
    "RUN_EVENTS",
    "RUN_IDENTITY_EVENT_ATTRIBUTE",
    "RUN_SPAN",
    "RUN_UNIT",
    "START_SPAN_NAMES",
    "UNFINISHED",
    "VERIFICATION_UNIT",
    "error_description",
    "is_error_outcome",
    "metric_attributes",
    "tystio_attributes",
    "release_attributes",
    "span_attributes",
    "span_family",
    "span_name",
]
