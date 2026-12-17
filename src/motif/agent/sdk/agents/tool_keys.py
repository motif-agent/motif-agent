import hashlib
import inspect
import secrets
from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING, Any, Literal, cast, get_args

from motif.agent.core.effects.ids import (
    GENERATION_SEPARATOR,
    GLOBAL_EFFECT_PREFIX,
    RESERVED_EFFECT_PREFIXES,
    RUN_EFFECT_PREFIX,
    GeneratedEffectId,
    call_effect_prefix,
    effect_id_part,
)
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution._internals import run_scope_of, runtime_of
from motif.agent.sdk.security.config import EffectKeyRequired

if TYPE_CHECKING:
    from motif.agent.sdk.agents.decorators import Registered
    from motif.agent.sdk.execution.context import Context

KeyScope = Literal["global", "run", "explicit", "call"]
KEYLESS_SCOPES: frozenset[KeyScope] = frozenset({"explicit", "call"})
CALL_TOKEN_BYTES = 16
KeySource = str | Callable[[dict[str, Any]], str | int]
DIGEST_HEX_LENGTH = 32


class ToolKey:
    def __init__(self, source: KeySource | None, scope: KeyScope | None) -> None:
        self.source = source
        self.scope = scope


def validate_tool_key(
    module: str, key: object, key_scope: object, signature: inspect.Signature | None
) -> ToolKey:
    if key_scope is not None and key_scope not in get_args(KeyScope):
        raise SdkError(
            f"{module}: register: key_scope {key_scope!r} must be one of {list(get_args(KeyScope))}"
        )
    scope = cast(KeyScope | None, key_scope)
    if key is None:
        if key_scope is not None and key_scope not in KEYLESS_SCOPES:
            raise SdkError(
                f"{module}: register: key_scope '{key_scope}' needs a key; "
                "only 'explicit' and 'call' may be given without one"
            )
        return ToolKey(None, scope)
    if key_scope == "explicit":
        raise SdkError(
            f"{module}: register: key_scope 'explicit' contradicts a key; "
            "drop the key or choose 'global' or 'run'"
        )
    if key_scope == "call":
        raise SdkError(
            f"{module}: register: key_scope 'call' contradicts a key; every call is "
            "a separate effect with no duplicate protection, so drop the key or choose "
            "'global' or 'run'"
        )
    if scope is None:
        raise SdkError(
            f"{module}: register: key needs key_scope 'global' (one effect per key value across "
            "runs) or 'run' (one effect per key value within a run)"
        )
    if isinstance(key, str):
        if signature is not None and key not in signature.parameters:
            raise SdkError(f"{module}: register: key '{key}' is not a parameter")
    elif not callable(key):
        raise SdkError(f"{module}: register: key must be a parameter name or a callable")
    return ToolKey(cast(KeySource, key), scope)


def _key_value(module: str, label: str, value: object) -> str | int:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise SdkError(f"{module}: tool: {label}: key value must be str or int")
    if value == "":
        raise SdkError(f"{module}: tool: {label}: key value must not be empty")
    return value


def key_digest(value: str | int) -> str:
    tagged = f"i:{value}" if isinstance(value, int) else f"s:{value}"
    return hashlib.sha256(tagged.encode("utf-8")).hexdigest()[:DIGEST_HEX_LENGTH]


def route_label(resource: str, action: str) -> str:
    return ".".join(effect_id_part(part).replace(".", "%2E") for part in (resource, action))


def accepted_effect_id(module: str, effect_id: str) -> str:
    if isinstance(effect_id, GeneratedEffectId):
        return str.__str__(effect_id)
    if isinstance(effect_id, str) and effect_id.startswith(RESERVED_EFFECT_PREFIXES):
        raise SdkError(
            f"{module}: tool: effect_id '{effect_id}' starts with a prefix reserved "
            f"for generated ids {list(RESERVED_EFFECT_PREFIXES)}; choose another id"
        )
    if isinstance(effect_id, str) and GENERATION_SEPARATOR in effect_id:
        raise SdkError(
            f"{module}: tool: effect_id '{effect_id}' contains "
            f"'{GENERATION_SEPARATOR}', which marks retry generations of an effect; choose "
            "another id"
        )
    return effect_id


def _key_of(module: str, label: str, tool_key: ToolKey, arguments: dict[str, Any]) -> object:
    source = tool_key.source
    if isinstance(source, str):
        return arguments[source]
    if source is None:
        raise SdkError(f"{module}: tool: {label}: declares no key")
    try:
        return source(arguments)
    except Exception as error:
        raise SdkError(
            f"{module}: tool: {label}: key function raised {type(error).__name__}"
        ) from error


def tool_effect_id(  # noqa: MOT104 -- KeyScope is a public Literal that mypy checks
    ctx: "Context",
    registered: "Registered[..., Any]",
    args: tuple[Any, ...],
    kwargs: Mapping[str, Any],
    *,
    module: str,
) -> str:
    spec = node_spec_of(registered)
    if spec is None or spec.route is None:
        raise SdkError(f"{module}: tool: {registered!r} is not decorated with @register")
    _, resource, action = spec.route
    label = f"{resource}.{action}"
    tool_key: ToolKey = registered.tool_key
    if tool_key.scope == "explicit":
        raise SdkError(f"{module}: tool: {label}: key_scope 'explicit' needs effect_id=")
    if tool_key.scope == "call":
        prefix = call_effect_prefix(run_scope_of(ctx).identity.key)
        token = secrets.token_hex(CALL_TOKEN_BYTES)
        return GeneratedEffectId(f"{prefix}{route_label(resource, action)}:{token}")
    if tool_key.source is None:
        if runtime_of(ctx).effect_keys_required:
            raise EffectKeyRequired(unkeyed_message(f"{module}: tool", [label]))
        return next(ctx.effect_ids(label))
    bound = registered._signature.bind(*args, **kwargs)
    bound.apply_defaults()
    value = _key_value(module, label, _key_of(module, label, tool_key, dict(bound.arguments)))
    text = key_digest(value)
    routed = route_label(resource, action)
    if tool_key.scope == "global":
        return GeneratedEffectId(f"{GLOBAL_EFFECT_PREFIX}{routed}:{text}")
    return GeneratedEffectId(f"{RUN_EFFECT_PREFIX}{effect_id_part(ctx.run_id)}:{routed}:{text}")


def unkeyed_message(prefix: str, labels: Iterable[str]) -> str:
    return (
        f"{prefix}: {', '.join(labels)} declare no key and no key_scope but the effect "
        "journal is durable; declare register(..., key=..., key_scope='global' or 'run') to "
        "prevent duplicates, "
        "key_scope='explicit' and pass effect_id=, or key_scope='call' for a side-effect-free "
        "lookup where every call is a separate effect with no duplicate protection"
    )


def require_tool_keys(module: str, registered: Iterable["Registered[..., Any]"]) -> None:
    labels: list[str] = []
    for function in registered:
        spec = node_spec_of(function)
        if spec is None or spec.route is None:
            continue
        tool_key = function.tool_key
        if tool_key.source is None and tool_key.scope is None:
            _, resource, action = spec.route
            labels.append(f"{resource}.{action}")
    if labels:
        raise EffectKeyRequired(unkeyed_message(f"{module}: registered", labels))


__all__ = [
    "KEYLESS_SCOPES",
    "KeyScope",
    "KeySource",
    "ToolKey",
    "accepted_effect_id",
    "key_digest",
    "require_tool_keys",
    "tool_effect_id",
    "validate_tool_key",
]
