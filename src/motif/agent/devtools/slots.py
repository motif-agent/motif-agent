import functools
import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from motif.agent.core.kernel import OperationKind, Route
from motif.agent.sdk.nodes import NodeKind, NodeSpec, node_spec_of, route_text
from motif.agent.sdk.runtime import Runtime

VERIFIER_SLOT_PREFIX = "verifier:"
SEMANTIC_EQUIVALENCE_NOTE = (
    "같은 시그니처·경로·차원을 만족해도 의미상 동등함은 보장되지 않습니다. "
    "교체한 구성은 런타임이 시작할 때 다시 검증합니다."
)
VERIFIER_IDENTITY_ATTRIBUTES = ("verifier_id", "verifier_version", "dimension_id")
BYTES_ANNOTATIONS: tuple[object, ...] = (inspect.Parameter.empty, bytes, "bytes")
VERIFY_ARGUMENTS = ("calls", "subject", "evidence")


@dataclass(frozen=True)
class Slot:
    slot_id: str
    kind: str
    target: str
    route: Route | None = None
    dimension: str | None = None


@dataclass(frozen=True)
class CandidateReport:
    compatible: bool
    diagnostics: tuple[str, ...]
    snippet: str | None


def route_slot_kind(route: Route) -> str:
    kind = route[0]
    if kind is OperationKind.MODEL_CALL:
        return "model"
    if kind is OperationKind.TOOL_CALL:
        return "tool"
    return str(kind)


def route_slot(route: Route) -> Slot:
    text = route_text(route)
    return Slot(text, route_slot_kind(route), text, route=route)


def verifier_slot(dimension: str) -> Slot:
    return Slot(f"{VERIFIER_SLOT_PREFIX}{dimension}", "verifier", dimension, dimension=dimension)


def _named_owner(value: object) -> Any:
    return value if inspect.isclass(value) or inspect.isroutine(value) else type(value)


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


def _parameters(target: Callable[..., Any], drop_self: bool) -> inspect.Signature | None:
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


ADAPTER_CALL = "async __call__(content: bytes, operation: Operation)"
ADAPTER_CONTRACT = "content: bytes, operation: Operation → bytes"


def _adapter_problems(candidate: object) -> list[str]:
    target, drop_self = _call_target(candidate)
    if target is None:
        return [f"호출할 수 없는 객체입니다. {ADAPTER_CALL}가 필요합니다."]
    if not inspect.iscoroutinefunction(target):
        return [f"호출이 코루틴이 아닙니다. {ADAPTER_CALL}가 필요합니다."]
    signature = _parameters(target, drop_self)
    if signature is None:
        return ["호출 시그니처를 읽을 수 없습니다."]
    if not _binds(signature, 2):
        return [
            "content와 operation 두 개를 위치 인자로 받아야 합니다"
            "(어댑터는 content: bytes, operation: Operation으로 호출됩니다)."
        ]
    problems: list[str] = []
    content = next(iter(signature.parameters.values()))
    if content.annotation not in BYTES_ANNOTATIONS:
        problems.append(f"content 인자 타입이 bytes가 아닙니다({content.annotation!r}).")
    if signature.return_annotation not in BYTES_ANNOTATIONS:
        problems.append(f"반환 타입이 bytes가 아닙니다({signature.return_annotation!r}).")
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


def _route_mismatch(slot: Slot, declared: Route) -> list[str]:
    if declared == slot.route:
        return []
    return [f"선언한 경로 {route_text(declared)}가 슬롯 경로 {slot.target}와 다릅니다."]


def _route_problems(slot: Slot, candidate: object) -> list[str]:
    decorated = _decorated_tool(candidate)
    if decorated is not None:
        adapter, tool_spec = decorated
        declared = tool_spec.route
        problems = _adapter_problems(adapter)
        return problems + ([] if declared is None else _route_mismatch(slot, declared))
    problems = _adapter_problems(candidate)
    spec = node_spec_of(candidate)
    if slot.kind == "tool" and spec is not None and spec.route is not None:
        problems.extend(_route_mismatch(slot, spec.route))
    return problems


def _dimension_is_registered(runtime: Runtime, dimension: str) -> bool:
    try:
        runtime.analysis_configuration().registry.require_known([dimension])
    except Exception:
        logging.getLogger(__name__).debug(
            "devtools/slots.py: dimension_is_registered: dimension lookup failed", exc_info=True
        )
        return False
    return True


def _verify_problems(candidate: object) -> list[str]:
    verify, drop_self = _member(candidate, "verify")
    if verify is None or not callable(verify):
        return ["verify 메서드가 없습니다."]
    if not inspect.iscoroutinefunction(verify):
        return [
            "verify가 코루틴이 아닙니다. async def verify(calls, subject, evidence)가 필요합니다."
        ]
    signature = _parameters(verify, drop_self)
    if signature is None or not _binds(signature, len(VERIFY_ARGUMENTS)):
        return ["verify는 calls, subject, evidence 세 인자를 받아야 합니다."]
    return []


def _verifier_report(
    slot: Slot, candidate: object, runtime: Runtime
) -> tuple[list[str], list[str]]:
    identity = {name: getattr(candidate, name, None) for name in VERIFIER_IDENTITY_ATTRIBUTES}
    problems = [
        f"{name} 속성이 없거나 빈 문자열입니다."
        for name, value in identity.items()
        if not isinstance(value, str) or not value
    ]
    dimension = slot.dimension or slot.target
    declared = identity["dimension_id"]
    if isinstance(declared, str) and declared and declared != dimension:
        problems.append(f"선언한 차원 {declared}가 슬롯 차원 {dimension}와 다릅니다.")
    if not _dimension_is_registered(runtime, dimension):
        problems.append(f"차원 {dimension}가 차원 레지스트리에 등록되어 있지 않습니다.")
    problems.extend(_verify_problems(candidate))
    notes: list[str] = []
    if not problems:
        notes.append(f"차원 {dimension}를 선언합니다.")
        active = {
            (v.verifier_id, v.verifier_version, v.dimension_id)
            for v in runtime.components.verifiers
        }
        if tuple(identity.values()) in active:
            notes.append(
                "등록된 검증기와 식별자(verifier_id, verifier_version, dimension_id)가 같습니다. "
                "함께 등록하면 런타임이 중복으로 거부하므로 "
                "기존 검증기를 대체할 때만 쓸 수 있습니다."
            )
    return problems, notes


def _constructor_text(candidate: object) -> str:
    owner = _named_owner(candidate)
    name = getattr(owner, "__name__", None) or type(candidate).__name__
    is_routine = inspect.isroutine(candidate) and not isinstance(candidate, functools.partial)
    return name if is_routine else f"{name}()"


def _snippet(slot: Slot, candidate: object) -> str | None:
    if slot.kind == "verifier":
        return f"verifiers=[{_constructor_text(candidate)}]"
    decorated = _decorated_tool(candidate)
    if decorated is not None:
        return f"registered=[{decorated[1].name}]"
    if slot.route is None:
        return None
    kind, resource, action = slot.route
    parts = ", ".join(json.dumps(str(part)) for part in (kind, resource, action))
    return f"adapters={{({parts}): {_constructor_text(candidate)}}}"


def check_candidate(slot: Slot, candidate: object, runtime: Runtime) -> CandidateReport:
    if slot.kind == "verifier":
        problems, notes = _verifier_report(slot, candidate, runtime)
    else:
        problems = _route_problems(slot, candidate)
        notes = (
            []
            if problems
            else [f"{slot.target} 경로의 어댑터 호출 계약({ADAPTER_CONTRACT})을 만족합니다."]
        )
    compatible = not problems
    diagnostics = (*problems, *notes, SEMANTIC_EQUIVALENCE_NOTE)
    return CandidateReport(
        compatible, diagnostics, _snippet(slot, candidate) if compatible else None
    )
