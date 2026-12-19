import functools
import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import Any, Concatenate, cast, overload

from tystio.agent.kernel.checks import is_nonempty_text
from tystio.agent.kernel.digest import UnverifiableValue, canonical_bytes, exact_json, strict_json
from tystio.agent.kernel.effects.errors import (
    DefinitelyNotExecuted,
    EffectAlreadyRecorded,
    EffectRecordExists,
    JournalUnavailable,
)
from tystio.agent.kernel.effects.ids import RUN_EFFECT_PREFIX
from tystio.agent.kernel.effects.state import EffectCertainty, EffectState, RecoveryMode
from tystio.agent.kernel.operation import Operation, OperationKind, Route
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.sdk.agents.nodes import (
    NodeKind,
    NodeSpec,
    location_of,
    mark_node,
    node_id_of,
    node_spec_of,
    require_async,
)
from tystio.agent.sdk.agents.tool_keys import (
    KeyScope,
    KeySource,
    ToolKey,
    tool_effect_id,
    validate_tool_key,
)
from tystio.agent.sdk.errors import (
    RETRY_SAFE_CERTAINTIES,
    EffectIdConflict,
    SdkError,
    ToolOutcomeUnconfirmed,
    recorded_certainty,
)
from tystio.agent.sdk.execution.context import Context
from tystio.agent.sdk.execution.effect_calls import require_permission
from tystio.agent.sdk.execution.frame import derived, frame_of

type ContextFunction[**P, R] = Callable[Concatenate[Context, P], Awaitable[R]]

MODULE = "sdk/agents/registered.py"

LOOKUP_HINT = (
    "; if the tool only reads and repeating it is harmless, there is nothing to protect or "
    "reconcile: for a side-effect-free lookup declare key_scope='call' instead of a key"
)


def _cause_of(outcome: object) -> BaseException | None:
    cause = getattr(outcome, "cause", None)
    return cause if isinstance(cause, BaseException) else None


async def _recorded_state(ctx: Context, effect_id: str) -> EffectState | None:
    frame = frame_of(ctx)
    journal_id = frame.journal_effect_id(effect_id)
    try:
        return await frame.services.effects.read_journal(
            lambda journal: journal.state_of(journal_id)
        )
    except JournalUnavailable:
        return None


async def _conflict(
    ctx: Context, effect_id: str, error: EffectAlreadyRecorded | EffectRecordExists
) -> EffectIdConflict:
    if isinstance(error, EffectRecordExists):
        state = error.state
        certainty = error.certainty
    else:
        state = await _recorded_state(ctx, effect_id)
        certainty = recorded_certainty(state)
    prefix = f"{MODULE}: tool: effect '{effect_id}'"
    name = "not readable" if state is None else state.value
    if certainty is EffectCertainty.CONFIRMED:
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
        state=state,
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
        mark_node(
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

    async def __call__(self, ctx: Context, /, *args: P.args, **kwargs: P.kwargs) -> R:
        """Run the tool once under the id its declared key gives."""
        return await self.dispatch(ctx, args, kwargs)

    async def dispatch(
        self,
        ctx: Context,
        args: tuple[Any, ...],
        kwargs: Mapping[str, Any],
        *,
        effect_id: str | None = None,
    ) -> R:
        """Run the tool once under ``effect_id``, or under the id its declared key gives."""
        arguments = self.arguments(args, kwargs, module=MODULE)
        if effect_id is None:
            effect_id = tool_effect_id(frame_of(ctx), self, arguments, module=MODULE)
        _, resource, action = self.route
        tool_context = derived(ctx, frame_of(ctx).at_node(self._node_id))
        try:
            outcome = await tool_context.call(resource, action, arguments, effect_id=effect_id)
        except (EffectAlreadyRecorded, EffectRecordExists) as error:
            raise await _conflict(ctx, effect_id, error) from error
        if outcome.state is not EffectState.CONFIRMED or outcome.result is None:
            raise ToolOutcomeUnconfirmed(effect_id, outcome.state, module=MODULE) from _cause_of(
                outcome
            )
        try:
            value = exact_json(outcome.result)
        except UnverifiableValue as lossy:
            raise UnverifiableValue(
                f"{MODULE}: tool: effect '{effect_id}' ran (state confirmed) "
                f"but its result cannot be decoded exactly ({lossy}); do not run it again; "
                "return amounts as strings and each key once from the tool"
            ) from lossy
        return cast(R, value if self._decode is None else self._decode(value))

    def arguments(
        self, args: tuple[Any, ...], kwargs: Mapping[str, Any], *, module: str
    ) -> dict[str, Any]:
        """The arguments by parameter name, defaults filled: the value every tool path records."""
        try:
            bound = self._signature.bind(*args, **kwargs)
        except TypeError as error:
            _, resource, action = self.route
            raise SdkError(
                f"{module}: tool: {resource}.{action}: arguments do not match "
                f"{self.implementation.__name__}{self._signature}: {error}"
            ) from None
        bound.apply_defaults()
        return dict(bound.arguments)

    async def adapter(self, content: bytes, operation: Operation) -> bytes:
        bound = self._bind_payload(content)
        result = await self.implementation(*bound.args, **bound.kwargs)
        encoded = result if self._encode is None else self._encode(result)
        return canonical_bytes(encoded)

    def _bind_payload(self, content: bytes) -> inspect.BoundArguments:
        try:
            payload = strict_json(content)
            if not isinstance(payload, dict) or not set(payload) <= set(self._signature.parameters):
                raise ValueError(f"{MODULE}: bind_payload: payload names unknown parameters")
            bound = inspect.BoundArguments(
                self._signature,
                {name: payload[name] for name in self._signature.parameters if name in payload},
            )
            self._signature.bind(*bound.args, **bound.kwargs)
        except (ValueError, TypeError) as error:
            raise DefinitelyNotExecuted(
                f"{MODULE}: register: payload does not match {self.implementation.__name__}"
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
        require_async(MODULE, target, "register")
        permission = self._permission
        return Registered(
            target,
            (OperationKind.TOOL_CALL, permission.resource, permission.action),
            encode=self._encode,
            decode=self._decode,
            recovery=self._recovery,
            description=self._description,
            tool_key=validate_tool_key(
                MODULE, self._tool_key.source, self._tool_key.scope, inspect.signature(target)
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
                f"{MODULE}: register: encode, decode, recovery, description, key and "
                f"key_scope apply to tool functions, not to {spec.kind.value} '{spec.name}'"
            )
        permission = self._permission

        @functools.wraps(node)
        async def run_registered(ctx: Context, /, *args: Any, **kwargs: Any) -> Any:
            await require_permission(frame_of(ctx), permission)
            return await node(ctx, *args, **kwargs)

        mark_node(run_registered, replace(spec, permission=permission))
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
    if not (is_nonempty_text(resource) and is_nonempty_text(action)):
        raise SdkError(f"{MODULE}: register: resource and action must be non-empty text")
    return _Registration(
        Permission(resource, action),
        encode=encode,
        decode=decode,
        recovery=recovery,
        description=description,
        tool_key=validate_tool_key(MODULE, key, key_scope, None),
    )


__all__ = ["Registered", "register"]
