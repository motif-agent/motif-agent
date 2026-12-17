import functools
import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from motif.agent.core.mediation.kernel import OperationKind, Route
from motif.agent.sdk.agents.nodes import NodeKind, NodeSpec, node_spec_of, route_text
from motif.agent.sdk.execution.runtime import Runtime

MODULE = "devtools/slots.py"

VERIFIER_SLOT_PREFIX = "verifier:"
SEMANTIC_EQUIVALENCE_NOTE = (
    "Matching the signature, route and dimension does not guarantee equivalent behaviour. "
    "The runtime validates the replaced configuration again when it starts."
)
VERIFIER_IDENTITY_ATTRIBUTES = ("verifier_id", "verifier_version", "dimension_id")
BYTES_ANNOTATIONS: tuple[object, ...] = (inspect.Parameter.empty, bytes, "bytes")
VERIFY_ARGUMENTS = ("calls", "subject", "evidence")
ADAPTER_CALL = "async __call__(content: bytes, operation: Operation)"
ADAPTER_CONTRACT = "content: bytes, operation: Operation → bytes"


class SlotKind(StrEnum):
    MODEL = "model"
    SERVICE = "service"
    TOOL = "tool"
    INVOKE = "invoke"
    STATE_WRITE = "state_write"
    RELEASE = "release"
    VERIFIER = "verifier"


ROUTE_SLOT_KINDS = MappingProxyType(
    {
        OperationKind.MODEL_CALL: SlotKind.MODEL,
        OperationKind.SERVICE_CALL: SlotKind.SERVICE,
        OperationKind.TOOL_CALL: SlotKind.TOOL,
        OperationKind.INVOKE: SlotKind.INVOKE,
        OperationKind.STATE_WRITE: SlotKind.STATE_WRITE,
        OperationKind.RELEASE: SlotKind.RELEASE,
    }
)


@dataclass(frozen=True)
class ImplementationSlot:
    slot_id: str
    kind: SlotKind
    target: str
    route: Route | None = None
    dimension: str | None = None


@dataclass(frozen=True)
class CandidateReport:
    compatible: bool
    diagnostics: tuple[str, ...]
    snippet: str | None


def route_slot_kind(route: Route) -> SlotKind:
    return ROUTE_SLOT_KINDS[route[0]]


def route_slot(route: Route) -> ImplementationSlot:
    text = route_text(route)
    return ImplementationSlot(text, route_slot_kind(route), text, route=route)


def verifier_slot(dimension: str) -> ImplementationSlot:
    return ImplementationSlot(
        f"{VERIFIER_SLOT_PREFIX}{dimension}", SlotKind.VERIFIER, dimension, dimension=dimension
    )


def _wraps_a_function(value: object) -> bool:
    return not inspect.isclass(value) and inspect.isroutine(getattr(value, "__wrapped__", None))


def _named_owner(value: object) -> Any:
    named = inspect.isclass(value) or inspect.isroutine(value) or _wraps_a_function(value)
    return value if named else type(value)


def implementation_of(value: object) -> str:
    bound_spec = node_spec_of(getattr(value, "__self__", None))
    if bound_spec is not None:
        return bound_spec.node_id
    owner = _named_owner(value)
    module = getattr(owner, "__module__", None) or "unknown"
    qualname = getattr(owner, "__qualname__", None) or type(value).__qualname__
    return f"{module}.{qualname}"


def version_of(value: object) -> str | None:
    for attribute in ("verifier_version", "version"):
        found = getattr(value, attribute, None)
        if isinstance(found, str) and found:
            return found
    return None


def _class_member(owner: type, name: str) -> Any:
    for klass in owner.__mro__:
        if klass is not object and name in vars(klass):
            return vars(klass)[name]
    return None


def _member(candidate: object, name: str) -> tuple[Any, bool]:
    if inspect.isclass(candidate):
        return _class_member(candidate, name), True
    return getattr(candidate, name, None), False


def _call_target(candidate: object) -> tuple[Any, bool]:
    if inspect.isclass(candidate):
        return _class_member(candidate, "__call__"), True
    if inspect.isroutine(candidate) or isinstance(candidate, functools.partial):
        return candidate, False
    if callable(candidate):
        return candidate.__call__, False
    return None, False


def _parameters(target: Callable[..., Any], *, drop_self: bool) -> inspect.Signature | None:
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return None
    parameters = list(signature.parameters.values())
    if drop_self:
        parameters = parameters[1:]
    return signature.replace(parameters=parameters)


def _binds(signature: inspect.Signature, count: int) -> bool:
    try:
        signature.bind(*([None] * count))
    except TypeError:
        return False
    return True


def _adapter_problems(candidate: object) -> list[str]:
    target, drop_self = _call_target(candidate)
    if target is None:
        return [f"The object is not callable. It must be {ADAPTER_CALL}."]
    if not inspect.iscoroutinefunction(target):
        return [f"The call is not a coroutine. It must be {ADAPTER_CALL}."]
    signature = _parameters(target, drop_self=drop_self)
    if signature is None:
        return ["The call signature cannot be read."]
    if not _binds(signature, 2):
        return [
            "It must take content and operation as two positional arguments "
            "(adapters are called with content: bytes, operation: Operation)."
        ]
    problems: list[str] = []
    content = next(iter(signature.parameters.values()))
    if content.annotation not in BYTES_ANNOTATIONS:
        problems.append(f"The content argument is not typed bytes ({content.annotation!r}).")
    if signature.return_annotation not in BYTES_ANNOTATIONS:
        problems.append(f"The return type is not bytes ({signature.return_annotation!r}).")
    return problems


def _decorated_tool(candidate: object) -> tuple[object, NodeSpec] | None:
    owner = candidate
    if inspect.ismethod(candidate) and candidate.__name__ == "adapter":
        owner = candidate.__self__
    spec = node_spec_of(owner)
    adapter = getattr(owner, "adapter", None)
    if spec is None or spec.kind is not NodeKind.REGISTERED or not callable(adapter):
        return None
    return adapter, spec


def _route_mismatch(slot: ImplementationSlot, declared: Route) -> list[str]:
    if declared == slot.route:
        return []
    return [f"The declared route {route_text(declared)} differs from the slot route {slot.target}."]


def _route_problems(slot: ImplementationSlot, candidate: object) -> list[str]:
    decorated = _decorated_tool(candidate)
    if decorated is not None:
        adapter, tool_spec = decorated
        declared = tool_spec.route
        problems = _adapter_problems(adapter)
        return problems + ([] if declared is None else _route_mismatch(slot, declared))
    problems = _adapter_problems(candidate)
    spec = node_spec_of(candidate)
    if slot.kind == SlotKind.TOOL and spec is not None and spec.route is not None:
        problems.extend(_route_mismatch(slot, spec.route))
    return problems


def _verify_problems(candidate: object) -> list[str]:
    verify, drop_self = _member(candidate, "verify")
    if verify is None or not callable(verify):
        return ["It has no verify method."]
    if not inspect.iscoroutinefunction(verify):
        return ["verify is not a coroutine. It must be async def verify(calls, subject, evidence)."]
    signature = _parameters(verify, drop_self=drop_self)
    if signature is None or not _binds(signature, len(VERIFY_ARGUMENTS)):
        return ["verify must take three arguments: calls, subject, evidence."]
    return []


def _verifier_report(
    slot: ImplementationSlot, candidate: object, runtime: Runtime
) -> tuple[list[str], list[str]]:
    identity = {name: getattr(candidate, name, None) for name in VERIFIER_IDENTITY_ATTRIBUTES}
    problems = [
        f"The {name} attribute is missing or an empty string."
        for name, value in identity.items()
        if not isinstance(value, str) or not value
    ]
    dimension = slot.dimension or slot.target
    declared = identity["dimension_id"]
    if isinstance(declared, str) and declared and declared != dimension:
        problems.append(
            f"The declared dimension {declared} differs from the slot dimension {dimension}."
        )
    if dimension not in runtime.inventory().analysis.registry.dimension_ids:
        problems.append(f"The dimension {dimension} is not registered in the dimension registry.")
    problems.extend(_verify_problems(candidate))
    notes: list[str] = []
    if not problems:
        notes.append(f"It declares the dimension {dimension}.")
        active = {
            (v.verifier_id, v.verifier_version, v.dimension_id)
            for v in runtime.inventory().components.verifiers
        }
        if tuple(identity.values()) in active:
            notes.append(
                "Its identity (verifier_id, verifier_version, dimension_id) matches a registered "
                "verifier. The runtime refuses both as duplicates, "
                "so it can only replace the existing verifier."
            )
    return problems, notes


def _takes_no_arguments(owner: type) -> bool:
    try:
        inspect.signature(owner).bind()
    except (TypeError, ValueError):
        return False
    return True


def _constructor_text(candidate: object) -> str | None:
    if isinstance(candidate, functools.partial) or inspect.ismethod(candidate):
        return None
    owner = _named_owner(candidate)
    name = getattr(owner, "__name__", None)
    if not isinstance(name, str) or not name.isidentifier():
        return None
    if inspect.isroutine(candidate) or _wraps_a_function(candidate):
        return name
    return f"{name}()" if _takes_no_arguments(owner) else None


def _snippet(slot: ImplementationSlot, candidate: object) -> str | None:
    decorated = _decorated_tool(candidate)
    if slot.kind != SlotKind.VERIFIER and decorated is not None:
        return f"registered=[{decorated[1].name}]"
    text = _constructor_text(candidate)
    if text is None:
        return None
    if slot.kind == SlotKind.VERIFIER:
        return f"verifiers=[{text}]"
    if slot.route is None:
        return None
    kind, resource, action = slot.route
    parts = ", ".join(json.dumps(str(part)) for part in (kind, resource, action))
    return f"adapters={{({parts}): {text}}}"


def check_candidate(
    slot: ImplementationSlot, candidate: object, runtime: Runtime
) -> CandidateReport:
    if slot.kind == SlotKind.VERIFIER:
        problems, notes = _verifier_report(slot, candidate, runtime)
    else:
        problems = _route_problems(slot, candidate)
        notes = (
            []
            if problems
            else [
                f"It meets the adapter call contract ({ADAPTER_CONTRACT}) "
                f"of the {slot.target} route."
            ]
        )
    compatible = not problems
    diagnostics = (*problems, *notes, SEMANTIC_EQUIVALENCE_NOTE)
    return CandidateReport(
        compatible, diagnostics, _snippet(slot, candidate) if compatible else None
    )


__all__ = [
    "SEMANTIC_EQUIVALENCE_NOTE",
    "CandidateReport",
    "ImplementationSlot",
    "SlotKind",
    "check_candidate",
    "implementation_of",
    "route_slot",
    "route_slot_kind",
    "verifier_slot",
    "version_of",
]
