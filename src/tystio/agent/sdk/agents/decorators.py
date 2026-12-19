import functools
import inspect
from collections.abc import Callable, Iterable, Sequence
from typing import Any, overload

from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.dimensions import is_dimension_id
from tystio.agent.kernel.operation import OperationKind, Route
from tystio.agent.kernel.receipts import Verdict
from tystio.agent.platform.ids import new_id
from tystio.agent.sdk.agents.agent_calls import (
    AgentRef,
    adopt_receipts,
    declared_agents,
    enter_agent,
    own_releases,
    require_released_return,
)
from tystio.agent.sdk.agents.nodes import (
    NodeKind,
    NodeSpec,
    location_of,
    mark_node,
    node_id_of,
    require_async,
)
from tystio.agent.sdk.agents.registered import ContextFunction, Registered
from tystio.agent.sdk.audit.observation import ResultKind
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.execution.context import Context
from tystio.agent.sdk.execution.frame import derived, frame_of
from tystio.agent.sdk.execution.receipts import verify_with_codes
from tystio.agent.sdk.execution.scopes import AGENT_UNIT_ATTRIBUTES, PROFILE_ATTRIBUTE
from tystio.agent.sdk.profile import Setting

MODULE = "sdk/agents/decorators.py"


class VerificationFailed(SdkError):
    def __init__(self, dimension: str, verdict: Verdict, reason_codes: tuple[str, ...]) -> None:
        codes = ", ".join(reason_codes) or "none"
        super().__init__(
            f"{MODULE}: grants: '{dimension}' was {verdict.value}; reason codes: {codes}"
        )
        self.dimension = dimension
        self.verdict = verdict
        self.reason_codes = reason_codes


def _require_policy(ctx: Context, node_id: str, requires: tuple[str, ...]) -> None:
    missing = sorted(set(requires) - ctx.release_policy.required_dimensions)
    if missing:
        raise SdkError(
            f"{MODULE}: requires: agent '{node_id}' requires {missing} but the "
            "runtime release policy does not; register it with Runtime.development(agents=[...]) "
            "or Runtime.local(agents=[...])"
        )


def _refuse_registered_tool(function: Any, decorator: str) -> None:
    if isinstance(function, Registered):
        raise SdkError(
            f"{MODULE}: {decorator}: '{function.implementation.__name__}' is a "
            f"registered tool; put @register outside @{decorator}, not inside it"
        )


def _call_scope(calls: Iterable[Route] | None) -> frozenset[Route] | None:
    if calls is None:
        return None
    scope: set[Route] = set()
    for route in calls:
        shaped = isinstance(route, tuple) and len(route) == 3
        if not shaped or not isinstance(route[0], OperationKind):
            raise SdkError(f"{MODULE}: calls: {route!r} must be (OperationKind, resource, action)")
        if not all(isinstance(part, str) and part for part in route[1:]):
            raise SdkError(f"{MODULE}: calls: {route!r} needs a resource and an action")
        scope.add(route)
    return frozenset(scope)


def _wrap_agent[**P, R](
    function: ContextFunction[P, R],
    requires: tuple[str, ...],
    description: str | None,
    calls: frozenset[Route] | None = None,
    *,
    calls_agents: frozenset[str] | None = None,
    delegates_to: frozenset[str] | None = None,
) -> ContextFunction[P, R]:
    _refuse_registered_tool(function, "agent")
    require_async(MODULE, function, "agent")
    node_id = node_id_of(function)

    @functools.wraps(function)
    async def run_agent(ctx: Context, /, *args: P.args, **kwargs: P.kwargs) -> R:
        operation_id = new_id()
        caller = frame_of(ctx)
        entered = await enter_agent(caller, node_id, calls_agents, delegates_to)
        frame = (
            caller.for_agent(function.__name__, node_id=node_id)
            .within(calls)
            .enter_invocation(entered)
            .scoped(operation_id)
        )
        bound = derived(ctx, frame)
        await frame.open_run()
        _require_policy(bound, node_id, requires)
        unit = {
            "operation_id": operation_id,
            "parent_operation_id": ctx.scope_operation_id,
        }
        await frame.audit(AuditEventType.BLOCK_STARTED, attributes=AGENT_UNIT_ATTRIBUTES, **unit)
        try:
            with frame.trace_scope(operation_id):
                result = await function(bound, *args, **kwargs)
                if requires and frame.isolated:
                    result = await own_releases(frame, result)
                if frame.services.require_released_returns:
                    require_released_return(frame, node_id, result, decides_itself=bool(requires))
        except BaseException as error:
            await frame.audit_failed(error, attributes=AGENT_UNIT_ATTRIBUTES, **unit)
            raise
        if frame.isolated:
            adopt_receipts(caller, frame)
        await frame.audit(AuditEventType.BLOCK_COMPLETED, attributes=AGENT_UNIT_ATTRIBUTES, **unit)
        return result

    mark_node(
        run_agent,
        NodeSpec(
            NodeKind.AGENT,
            node_id,
            function.__name__,
            description=description,
            requires=requires,
            location=location_of(function),
            calls=calls,
            calls_agents=calls_agents,
            delegates_to=delegates_to,
        ),
    )
    return run_agent


@overload
def agent[**P, R](function: ContextFunction[P, R], /) -> ContextFunction[P, R]: ...


@overload
def agent[**P, R](
    *,
    requires: Iterable[str] = (),
    description: str | None = None,
    calls: Iterable[Route] | None = None,
    calls_agents: Iterable[AgentRef] | None = None,
    delegates_to: Iterable[AgentRef] | None = None,
) -> Callable[[ContextFunction[P, R]], ContextFunction[P, R]]: ...


def agent[**P, R](
    function: ContextFunction[P, R] | None = None,
    /,
    *,
    requires: Iterable[str] = (),
    description: str | None = None,
    calls: Iterable[Route] | None = None,
    calls_agents: Iterable[AgentRef] | None = None,
    delegates_to: Iterable[AgentRef] | None = None,
) -> ContextFunction[P, R] | Callable[[ContextFunction[P, R]], ContextFunction[P, R]]:
    required = tuple(dict.fromkeys(requires))
    malformed = [dimension for dimension in required if not is_dimension_id(dimension)]
    if malformed:
        raise SdkError(
            f"{MODULE}: agent: requires: {malformed} must be '<namespace>.<name>' in "
            "lowercase, such as 'answer.present'"
        )
    scope = _call_scope(calls)
    callable_agents = declared_agents(calls_agents, "calls_agents")
    delegable_agents = declared_agents(delegates_to, "delegates_to")
    if function is not None:
        return _wrap_agent(
            function,
            required,
            description,
            scope,
            calls_agents=callable_agents,
            delegates_to=delegable_agents,
        )
    return functools.partial(
        _wrap_agent,
        requires=required,
        description=description,
        calls=scope,
        calls_agents=callable_agents,
        delegates_to=delegable_agents,
    )


def _settings_of(
    function: Callable[..., Any], settings: Iterable[Setting[Any]]
) -> tuple[Setting[Any], ...]:
    held = tuple(settings)
    parameters = inspect.signature(function).parameters
    seen: set[str] = set()
    for setting in held:
        if not isinstance(setting, Setting):
            raise SdkError(f"{MODULE}: block: settings: must be Setting objects")
        parameter = parameters.get(setting.parameter)
        if parameter is None or parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            raise SdkError(
                f"{MODULE}: block: settings: {setting.name} needs a keyword-only "
                f"parameter '{setting.parameter}' on {function.__name__}"
            )
        if setting.parameter in seen:
            raise SdkError(f"{MODULE}: block: settings: '{setting.parameter}' is set twice")
        seen.add(setting.parameter)
    return held


def _none_by_default(
    function: Callable[..., Any], settings: tuple[Setting[Any], ...]
) -> frozenset[str]:
    parameters = inspect.signature(function).parameters
    return frozenset(
        setting.parameter for setting in settings if parameters[setting.parameter].default is None
    )


def _appended(setting: Setting[Any], given: Any, held: Any) -> tuple[Any, ...]:
    if isinstance(given, str | bytes) or not isinstance(given, Sequence):
        raise SdkError(
            f"{MODULE}: block: {setting.parameter}: must be a sequence, to which "
            f"the profile's {setting.name} is added"
        )
    given = tuple(given)
    return (*given, *(item for item in held if not any(item is seen for seen in given)))


def _from_profile(
    ctx: Context,
    settings: tuple[Setting[Any], ...],
    kwargs: dict[str, Any],
    none_by_default: frozenset[str],
) -> str | None:
    profile = frame_of(ctx).services.profile
    if profile is None:
        return None
    filled = False
    for setting in settings:
        if setting not in profile:
            continue
        name = setting.parameter
        given = kwargs.get(name)
        if name not in kwargs or (given is None and name in none_by_default):
            kwargs[name] = profile.get(setting)
        elif setting.append:
            kwargs[name] = _appended(setting, given, profile.get(setting))
        else:
            continue
        filled = True
    return profile.name if filled else None


def _wrap_block[**P, R](
    function: ContextFunction[P, R],
    grants: tuple[str, ...],
    role: str | None,
    description: str | None,
    *,
    calls: frozenset[Route] | None = None,
    settings: Iterable[Setting[Any]] = (),
) -> ContextFunction[P, R]:
    _refuse_registered_tool(function, "block")
    require_async(MODULE, function, "block")
    node_id = node_id_of(function)
    declared = _settings_of(function, settings)
    none_by_default = _none_by_default(function, declared)
    role_attributes = {} if role is None else {"role": role}

    @functools.wraps(function)
    async def run_block(ctx: Context, /, *args: P.args, **kwargs: P.kwargs) -> R:
        profile = _from_profile(ctx, declared, kwargs, none_by_default) if declared else None
        attributes = (
            role_attributes if profile is None else {**role_attributes, PROFILE_ATTRIBUTE: profile}
        )
        operation_id = new_id()
        annotations: dict[str, str] = {}
        frame = (
            frame_of(ctx)
            .scoped(operation_id, node_id=node_id)
            .within(calls)
            .collecting(annotations)
        )
        scoped = derived(ctx, frame)
        unit = {
            "operation_id": operation_id,
            "parent_operation_id": ctx.scope_operation_id,
        }
        await frame.audit(AuditEventType.BLOCK_STARTED, attributes=attributes, **unit)
        try:
            with frame.trace_scope(operation_id):
                result = await function(scoped, *args, **kwargs)
                for dimension in grants:
                    verdict, codes = await verify_with_codes(frame, dimension, result)
                    if verdict is not Verdict.PASS:
                        raise VerificationFailed(dimension, verdict, codes)
        except BaseException as error:
            await frame.audit_failed(error, attributes={**attributes, **annotations}, **unit)
            raise
        await frame.audit(
            AuditEventType.BLOCK_COMPLETED, attributes={**attributes, **annotations}, **unit
        )
        frame.observe_result(ResultKind.BLOCK, result, **unit)
        return result

    mark_node(
        run_block,
        NodeSpec(
            NodeKind.BLOCK,
            node_id,
            function.__name__,
            role=role,
            description=description,
            grants=grants,
            location=location_of(function),
            calls=calls,
        ),
    )
    return run_block


@overload
def block[**P, R](function: ContextFunction[P, R], /) -> ContextFunction[P, R]: ...


@overload
def block[**P, R](
    *,
    grants: Iterable[str] = (),
    role: str | None = None,
    description: str | None = None,
    calls: Iterable[Route] | None = None,
    settings: Iterable[Setting[Any]] = (),
) -> Callable[[ContextFunction[P, R]], ContextFunction[P, R]]: ...


def block[**P, R](
    function: ContextFunction[P, R] | None = None,
    /,
    *,
    grants: Iterable[str] = (),
    role: str | None = None,
    description: str | None = None,
    calls: Iterable[Route] | None = None,
    settings: Iterable[Setting[Any]] = (),
) -> ContextFunction[P, R] | Callable[[ContextFunction[P, R]], ContextFunction[P, R]]:
    """Audit, scope and verify a block; settings left out (or None) come from the profile."""
    granted = tuple(dict.fromkeys(grants))
    scope = _call_scope(calls)
    declared = tuple(settings)
    if function is not None:
        return _wrap_block(function, granted, role, description, calls=scope, settings=declared)
    return functools.partial(
        _wrap_block,
        grants=granted,
        role=role,
        description=description,
        calls=scope,
        settings=declared,
    )


__all__ = ["VerificationFailed", "agent", "block"]
