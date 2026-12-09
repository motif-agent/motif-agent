import functools
import inspect
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import replace
from typing import Any, Concatenate, cast, overload

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    Verdict,
    VerificationCalls,
    VerificationResult,
)
from motif.agent.core.audit import AuditEventType
from motif.agent.core.digest import (
    Snapshot,
    UnverifiableValue,
    canonical_bytes,
    json_value_of,
    strict_json,
)
from motif.agent.core.effects import (
    RUN_EFFECT_PREFIX,
    DefinitelyNotExecuted,
    EffectState,
    IllegalTransition,
    RecoveryMode,
)
from motif.agent.core.effects import ToolOutcomeUnconfirmed as UnconfirmedToolOutcome
from motif.agent.core.mediation.kernel import Operation, OperationKind, Route
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.sdk.agents.agent_calls import (
    AgentRef,
    adopt_receipts,
    declared_agents,
    enter_agent,
    own_releases,
    require_released_return,
)
from motif.agent.sdk.agents.nodes import (
    NODE_SPEC_ATTRIBUTE,
    NodeKind,
    NodeSpec,
    location_of,
    node_id_of,
    node_spec_of,
)
from motif.agent.sdk.agents.tool_keys import (
    KeyScope,
    KeySource,
    ToolKey,
    accepted_effect_id,
    validate_tool_key,
)
from motif.agent.sdk.agents.verifier_shape import is_mediated
from motif.agent.sdk.audit.emitter import AuditWriteFailed
from motif.agent.sdk.audit.observation import ResultKind
from motif.agent.sdk.errors import (
    CONFIRMED,
    RETRY_SAFE_CERTAINTIES,
    EffectError,
    EffectIdConflict,
    SdkError,
    certainty_of_error,
    certainty_of_state,
)
from motif.agent.sdk.execution.context import Context, effect_unaudited, failure_reason
from motif.agent.sdk.execution.scopes import AGENT_UNIT_ATTRIBUTES
from motif.agent.sdk.profile import Setting

type ContextFunction[**P, R] = Callable[Concatenate[Context, P], Awaitable[R]]
VerifierOutcome = Verdict | VerificationResult
MediatedCheck = Callable[
    [VerificationCalls, Snapshot, tuple[Snapshot, ...]],
    VerifierOutcome | Awaitable[VerifierOutcome],
]
RuleCheck = Callable[[Snapshot, tuple[Snapshot, ...]], VerifierOutcome | Awaitable[VerifierOutcome]]


class VerificationFailed(SdkError):
    def __init__(self, dimension: str, verdict: Verdict, reason_codes: tuple[str, ...]) -> None:
        codes = ", ".join(reason_codes) or "none"
        super().__init__(
            f"sdk/agents/decorators.py: grants: '{dimension}' was {verdict.value}; reason codes: "
            f"{codes}"
        )
        self.dimension = dimension
        self.verdict = verdict
        self.reason_codes = reason_codes


class ToolOutcomeUnconfirmed(UnconfirmedToolOutcome, EffectError):
    effect_id: str
    state: EffectState

    def __init__(self, effect_id: str, state: EffectState) -> None:
        super().__init__(effect_id, state, module="sdk/agents/decorators.py")


def _mark(target: Any, spec: NodeSpec) -> None:
    setattr(target, NODE_SPEC_ATTRIBUTE, spec)


def _require_policy(ctx: Context, node_id: str, requires: tuple[str, ...]) -> None:
    missing = sorted(set(requires) - ctx.release_policy.required_dimensions)
    if missing:
        raise SdkError(
            f"sdk/agents/decorators.py: requires: agent '{node_id}' requires {missing} but the "
            "runtime release policy does not; register it with Runtime.development(agents=[...]) "
            "or Runtime.local(agents=[...])"
        )


def _refuse_registered_tool(function: Any, decorator: str) -> None:
    if isinstance(function, Registered):
        raise SdkError(
            f"sdk/agents/decorators.py: {decorator}: '{function.implementation.__name__}' is a "
            f"registered tool; put @register outside @{decorator}, not inside it"
        )


def _require_async(function: Any, decorator: str) -> None:
    if inspect.iscoroutinefunction(function):
        return
    if callable(function) and inspect.iscoroutinefunction(type(function).__call__):
        return
    name = getattr(function, "__name__", repr(function))
    raise SdkError(
        f"sdk/agents/decorators.py: {decorator}: '{name}' must be an async function (async def)"
    )


def _call_scope(calls: Iterable[Route] | None) -> frozenset[Route] | None:
    if calls is None:
        return None
    scope: set[Route] = set()
    for route in calls:
        shaped = isinstance(route, tuple) and len(route) == 3
        if not shaped or not isinstance(route[0], OperationKind):
            raise SdkError(
                f"sdk/agents/decorators.py: calls: {route!r} must be (OperationKind, resource, "
                "action)"
            )
        if not all(isinstance(part, str) and part for part in route[1:]):
            raise SdkError(
                f"sdk/agents/decorators.py: calls: {route!r} needs a resource and an action"
            )
        scope.add(route)
    return frozenset(scope)


def _wrap_agent[**P, R](
    function: ContextFunction[P, R],
    requires: tuple[str, ...],
    description: str | None,
    calls: frozenset[Route] | None = None,
    calls_agents: frozenset[str] | None = None,
    delegates_to: frozenset[str] | None = None,
) -> ContextFunction[P, R]:
    _refuse_registered_tool(function, "agent")
    _require_async(function, "agent")
    node_id = node_id_of(function)

    @functools.wraps(function)
    async def run_agent(ctx: Context, /, *args: P.args, **kwargs: P.kwargs) -> R:
        operation_id = uuid.uuid4().hex
        entered = await enter_agent(ctx, node_id, calls_agents, delegates_to)
        bound = ctx._for_agent(function.__name__, node_id=node_id)._within(calls)
        bound = bound._enter_invocation(entered).scoped(operation_id)
        await bound._open_run()
        _require_policy(bound, node_id, requires)
        unit = {
            "operation_id": operation_id,
            "parent_operation_id": ctx.scope_operation_id,
        }
        await bound._audit(AuditEventType.BLOCK_STARTED, attributes=AGENT_UNIT_ATTRIBUTES, **unit)
        try:
            with bound._trace_scope(operation_id):
                result = await function(bound, *args, **kwargs)
                if requires and bound._isolated:
                    result = await own_releases(bound, result)
                if requires and bound._runtime.require_released_returns:
                    require_released_return(bound, node_id, result)
        except BaseException as error:
            try:
                await bound._audit(
                    AuditEventType.BLOCK_FAILED,
                    reason_code=failure_reason(error),
                    attributes=AGENT_UNIT_ATTRIBUTES,
                    **unit,
                )
            except AuditWriteFailed as unrecorded:
                kept = effect_unaudited(error, unrecorded)
                if kept is None:
                    raise
                raise kept from unrecorded
            raise
        if bound._isolated:
            adopt_receipts(ctx, bound)
        await bound._audit(AuditEventType.BLOCK_COMPLETED, attributes=AGENT_UNIT_ATTRIBUTES, **unit)
        return result

    _mark(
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
    scope = _call_scope(calls)
    callable_agents = declared_agents(calls_agents, "calls_agents")
    delegable_agents = declared_agents(delegates_to, "delegates_to")
    if function is not None:
        return _wrap_agent(
            function, required, description, scope, callable_agents, delegable_agents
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
            raise SdkError("sdk/agents/decorators.py: block: settings: must be Setting objects")
        parameter = parameters.get(setting.parameter)
        if parameter is None or parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            raise SdkError(
                f"sdk/agents/decorators.py: block: settings: {setting.name} needs a keyword-only "
                f"parameter '{setting.parameter}' on {function.__name__}"
            )
        if setting.parameter in seen:
            raise SdkError(
                f"sdk/agents/decorators.py: block: settings: '{setting.parameter}' is set twice"
            )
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
            f"sdk/agents/decorators.py: block: {setting.parameter}: must be a sequence, to which "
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
    profile = ctx._runtime.profile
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
    calls: frozenset[Route] | None = None,
    settings: Iterable[Setting[Any]] = (),
) -> ContextFunction[P, R]:
    _refuse_registered_tool(function, "block")
    _require_async(function, "block")
    node_id = node_id_of(function)
    declared = _settings_of(function, settings)
    none_by_default = _none_by_default(function, declared)
    role_attributes = {} if role is None else {"role": role}

    @functools.wraps(function)
    async def run_block(ctx: Context, /, *args: P.args, **kwargs: P.kwargs) -> R:
        profile = _from_profile(ctx, declared, kwargs, none_by_default) if declared else None
        attributes = role_attributes if profile is None else {**role_attributes, "profile": profile}
        operation_id = uuid.uuid4().hex
        scoped = ctx.scoped(operation_id, node_id=node_id)._within(calls)
        annotations: dict[str, str] = {}
        scoped._annotations = annotations
        unit = {
            "operation_id": operation_id,
            "parent_operation_id": ctx.scope_operation_id,
        }
        await scoped._audit(AuditEventType.BLOCK_STARTED, attributes=attributes, **unit)
        try:
            with scoped._trace_scope(operation_id):
                result = await function(scoped, *args, **kwargs)
        except BaseException as error:
            try:
                await scoped._audit(
                    AuditEventType.BLOCK_FAILED,
                    reason_code=failure_reason(error),
                    attributes={**attributes, **annotations},
                    **unit,
                )
            except AuditWriteFailed as unrecorded:
                kept = effect_unaudited(error, unrecorded)
                if kept is None:
                    raise
                raise kept from unrecorded
            raise
        await scoped._audit(
            AuditEventType.BLOCK_COMPLETED, attributes={**attributes, **annotations}, **unit
        )
        scoped._observe_result(ResultKind.BLOCK, result, **unit)
        for dimension in grants:
            verdict, codes = await scoped._verify_with_codes(dimension, result)
            if verdict is not Verdict.PASS:
                raise VerificationFailed(dimension, verdict, codes)
        return result

    _mark(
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
        return _wrap_block(function, granted, role, description, scope, declared)
    return functools.partial(
        _wrap_block,
        grants=granted,
        role=role,
        description=description,
        calls=scope,
        settings=declared,
    )


LOOKUP_HINT = (
    "; if the tool only reads and repeating it is harmless, there is nothing to protect or "
    "reconcile: for a side-effect-free lookup declare key_scope='call' instead of a key"
)


def _cause_of(outcome: object) -> BaseException | None:
    cause = getattr(outcome, "cause", None)
    return cause if isinstance(cause, BaseException) else None


def _recorded_state(ctx: Context, effect_id: str) -> EffectState | None:
    try:
        return ctx._runtime.effects.journal.state_of(ctx._journal_effect_id(effect_id))
    except Exception:  # noqa: BLE001 -- an unreadable record reads as no recorded state
        return None


def _is_record_conflict(error: IllegalTransition) -> bool:
    return hasattr(error, "certainty") or "already has a record" in str(error)


def _conflict(ctx: Context, effect_id: str, error: IllegalTransition) -> EffectIdConflict:
    if hasattr(error, "state"):
        state = getattr(error, "state", None)
        certainty = certainty_of_error(error) or certainty_of_state(state)
    else:
        state = _recorded_state(ctx, effect_id)
        certainty = certainty_of_state(state)
    prefix = f"sdk/agents/decorators.py: tool: effect '{effect_id}'"
    name = "not readable" if state is None else str(getattr(state, "value", state))
    if certainty == CONFIRMED:
        message = (
            f"{prefix} already completed (state {name}) and was not run again; "
            "repeat it only as a separate effect, with a distinguishing value in the key"
        )
    elif certainty in RETRY_SAFE_CERTAINTIES:
        message = (
            f"{prefix} has a recorded attempt that did not execute (state "
            f"{name}) and was not run again; a new attempt needs a "
            "distinguishing value in the key, or ctx.retry under this one"
        )
    else:
        message = (
            f"{prefix} is in progress or its outcome is unknown (state {name}) and was not "
            "run again; outcome unknown; do not retry with a different key; reconcile with "
            "the provider first"
        )
    if effect_id.startswith(RUN_EFFECT_PREFIX):
        message += LOOKUP_HINT
    return EffectIdConflict(
        message,
        effect_id=effect_id,
        state=state if isinstance(state, EffectState) else None,
        certainty=certainty,
    )


class Registered[**P, R]:
    def __init__(
        self,
        implementation: Callable[P, Awaitable[R]],
        route: Route,
        *,
        encode: Callable[[Any], Any] | None,
        decode: Callable[[Any], Any] | None,
        recovery: RecoveryMode | None,
        description: str | None = None,
        tool_key: ToolKey | None = None,
    ) -> None:
        functools.update_wrapper(cast(Any, self), implementation)
        self.implementation = implementation
        self.tool_key = tool_key or ToolKey(None, None)
        self.route = route
        self.recovery = recovery
        self._encode = encode
        self._decode = decode
        self._signature = inspect.signature(implementation)
        self._node_id = node_id_of(implementation)
        _mark(
            self,
            NodeSpec(
                NodeKind.REGISTERED,
                self._node_id,
                implementation.__name__,
                description=description,
                route=route,
                location=location_of(implementation),
            ),
        )

    async def __call__(
        self, ctx: Context, effect_id: str, /, *args: P.args, **kwargs: P.kwargs
    ) -> R:
        bound = self._signature.bind(*args, **kwargs)
        bound.apply_defaults()
        _, resource, action = self.route
        accepted_effect_id(effect_id)
        tool_context = ctx._at_node(self._node_id)
        try:
            outcome = await tool_context.call(
                resource, action, dict(bound.arguments), effect_id=effect_id
            )
        except IllegalTransition as error:
            if isinstance(error, EffectIdConflict) or not _is_record_conflict(error):
                raise
            raise _conflict(ctx, effect_id, error) from error
        if outcome.state is not EffectState.CONFIRMED or outcome.result is None:
            raise ToolOutcomeUnconfirmed(effect_id, outcome.state) from _cause_of(outcome)
        try:
            value = json_value_of(outcome.result)
        except UnverifiableValue as lossy:
            raise UnverifiableValue(
                f"sdk/agents/decorators.py: tool: effect '{effect_id}' ran (state confirmed) "
                f"but its result cannot be decoded exactly ({lossy}); do not run it again; "
                "return amounts as strings and each key once from the tool"
            ) from lossy
        return cast(R, value if self._decode is None else self._decode(value))

    async def adapter(self, content: bytes, operation: Operation) -> bytes:
        bound = self._bind_payload(content)
        result = await self.implementation(*bound.args, **bound.kwargs)
        encoded = result if self._encode is None else self._encode(result)
        return canonical_bytes(encoded)

    def _bind_payload(self, content: bytes) -> inspect.BoundArguments:
        try:
            payload = strict_json(content)
            if not isinstance(payload, dict) or not set(payload) <= set(self._signature.parameters):
                raise ValueError(
                    "sdk/agents/decorators.py: bind_payload: payload names unknown parameters"
                )
            bound = inspect.BoundArguments(
                self._signature,
                {name: payload[name] for name in self._signature.parameters if name in payload},
            )
            self._signature.bind(*bound.args, **bound.kwargs)
        except (ValueError, TypeError) as error:
            raise DefinitelyNotExecuted(
                "sdk/agents/decorators.py: register: payload does not match "
                f"{self.implementation.__name__}"
            ) from error
        return bound


class _Registration:
    def __init__(
        self,
        permission: Permission,
        *,
        encode: Callable[[Any], Any] | None,
        decode: Callable[[Any], Any] | None,
        recovery: RecoveryMode | None,
        description: str | None,
        tool_key: ToolKey,
    ) -> None:
        self._permission = permission
        self._tool_key = tool_key
        self._encode = encode
        self._decode = decode
        self._recovery = recovery
        self._description = description

    @overload
    def __call__[**P, R](self, target: ContextFunction[P, R], /) -> ContextFunction[P, R]: ...

    @overload
    def __call__[**P, R](self, target: Callable[P, Awaitable[R]], /) -> Registered[P, R]: ...

    def __call__(self, target: Any, /) -> Any:
        spec = node_spec_of(target)
        if spec is not None and spec.kind in (NodeKind.AGENT, NodeKind.BLOCK):
            return self._register_node(target, spec)
        _require_async(target, "register")
        permission = self._permission
        return Registered(
            target,
            (OperationKind.TOOL_CALL, permission.resource, permission.action),
            encode=self._encode,
            decode=self._decode,
            recovery=self._recovery,
            description=self._description,
            tool_key=validate_tool_key(
                self._tool_key.source, self._tool_key.scope, inspect.signature(target)
            ),
        )

    def _register_node(self, node: Any, spec: NodeSpec) -> Any:
        if (
            self._encode,
            self._decode,
            self._recovery,
            self._description,
            self._tool_key.source,
            self._tool_key.scope,
        ) != (None, None, None, None, None, None):
            raise SdkError(
                "sdk/agents/decorators.py: register: encode, decode, recovery, description, key "
                "and "
                f"key_scope apply to tool functions, not to {spec.kind.value} '{spec.name}'"
            )
        permission = self._permission

        @functools.wraps(node)
        async def run_registered(ctx: Context, /, *args: Any, **kwargs: Any) -> Any:
            await ctx._require_permission(permission)
            return await node(ctx, *args, **kwargs)

        _mark(run_registered, replace(spec, permission=permission))
        return run_registered


def register(
    resource: str,
    action: str,
    *,
    key: KeySource | None = None,
    key_scope: KeyScope | None = None,
    encode: Callable[[Any], Any] | None = None,
    decode: Callable[[Any], Any] | None = None,
    recovery: RecoveryMode | None = None,
    description: str | None = None,
) -> _Registration:
    if not (isinstance(resource, str) and resource and isinstance(action, str) and action):
        raise SdkError(
            "sdk/agents/decorators.py: register: resource and action must be non-empty text"
        )
    return _Registration(
        Permission(resource, action),
        encode=encode,
        decode=decode,
        recovery=recovery,
        description=description,
        tool_key=validate_tool_key(key, key_scope, None),
    )


class FunctionVerifier:
    def __init__(
        self,
        function: MediatedCheck | RuleCheck,
        dimension: str,
        verifier_id: str,
        version: str,
        description: str | None = None,
        *,
        mediated: bool | None = None,
        needs_evidence: bool = False,
        uses_evidence: bool = True,
    ) -> None:
        if needs_evidence and not uses_evidence:
            raise SdkError(
                f"sdk/agents/decorators.py: verifier: '{verifier_id}' cannot need evidence and "
                "declare uses_evidence=False"
            )
        self._mediated = is_mediated(function, mediated)
        functools.update_wrapper(cast(Any, self), function)
        self.verifier_id = verifier_id
        self.verifier_version = version
        self.dimension_id = dimension
        self.mediated = self._mediated
        self.needs_evidence = needs_evidence
        self.uses_evidence = uses_evidence
        self._function = function
        _mark(
            self,
            NodeSpec(
                NodeKind.VERIFIER,
                node_id_of(function),
                function.__name__,
                description=description,
                dimension=dimension,
                verifier_id=verifier_id,
                verifier_version=version,
                location=location_of(function),
            ),
        )

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: tuple[Snapshot, ...]
    ) -> VerifierOutcome:
        if self.needs_evidence and not evidence:
            return VerificationResult(
                Verdict.UNKNOWN, (Diagnostic("evidence_missing", target=self.dimension_id),)
            )
        if self._mediated:
            produced = cast(MediatedCheck, self._function)(calls, subject, evidence)
        else:
            produced = cast(RuleCheck, self._function)(subject, evidence)
        if inspect.isawaitable(produced):
            return await produced
        return produced


def verifier(
    dimension: str,
    *,
    verifier_id: str | None = None,
    version: str = "1",
    description: str | None = None,
    mediated: bool | None = None,
    needs_evidence: bool = False,
    uses_evidence: bool = True,
) -> Callable[[MediatedCheck | RuleCheck], FunctionVerifier]:
    def decorate(function: MediatedCheck | RuleCheck) -> FunctionVerifier:
        return FunctionVerifier(
            function,
            dimension,
            verifier_id or function.__name__,
            version,
            description,
            mediated=mediated,
            needs_evidence=needs_evidence,
            uses_evidence=uses_evidence,
        )

    return decorate
