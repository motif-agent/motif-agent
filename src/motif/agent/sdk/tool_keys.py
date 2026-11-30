import hashlib
import inspect
from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING, Any, Literal, cast, get_args

from motif.agent.core.effects import effect_ids_for
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.nodes import node_spec_of
from motif.agent.sdk.security import EffectKeyRequired

if TYPE_CHECKING:
    from motif.agent.sdk.context import Context

KeyScope = Literal["global", "run", "explicit"]
KeySource = str | Callable[[dict[str, Any]], str | int]
DIGEST_HEX_LENGTH = 32


class ToolKey:
    def __init__(
        self, source: KeySource | None, scope: KeyScope | None, plain: bool = False
    ) -> None:
        self.source = source
        self.scope = scope
        self.plain = plain


def validate_tool_key(
    key: object,
    key_scope: object,
    signature: inspect.Signature | None,
    key_plain: bool = False,
) -> ToolKey:
    if key_scope is not None and key_scope not in get_args(KeyScope):
        raise SdkError(
            f"sdk/decorators.py: register: key_scope {key_scope!r} must be one of "
            f"{list(get_args(KeyScope))}"
        )
    scope = cast(KeyScope | None, key_scope)
    if key is None:
        if key_scope not in (None, "explicit"):
            raise SdkError(
                f"sdk/decorators.py: register: key_scope '{key_scope}' needs a key; "
                "only 'explicit' may be given without one"
            )
        if key_plain:
            raise SdkError("sdk/decorators.py: register: key_plain needs a key")
        return ToolKey(None, scope)
    if key_scope == "explicit":
        raise SdkError(
            "sdk/decorators.py: register: key_scope 'explicit' contradicts a key; "
            "drop the key or choose 'global' or 'run'"
        )
    if isinstance(key, str):
        if signature is not None and key not in signature.parameters:
            raise SdkError(f"sdk/decorators.py: register: key '{key}' is not a parameter")
    elif not callable(key):
        raise SdkError("sdk/decorators.py: register: key must be a parameter name or a callable")
    return ToolKey(cast(KeySource, key), scope or "run", bool(key_plain))


def _key_text(label: str, value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise SdkError(f"sdk/context.py: tool: {label}: key value must be str or int")
    text = str(value)
    if not text:
        raise SdkError(f"sdk/context.py: tool: {label}: key value must not be empty")
    return text


def key_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:DIGEST_HEX_LENGTH]


def tool_effect_id(
    ctx: "Context", registered: Any, args: tuple[Any, ...], kwargs: Mapping[str, Any]
) -> str:
    spec = node_spec_of(registered)
    if spec is None or spec.route is None:
        raise SdkError(f"sdk/context.py: tool: {registered!r} is not decorated with @register")
    _, resource, action = spec.route
    label = f"{resource}.{action}"
    tool_key: ToolKey = registered.tool_key
    if tool_key.scope == "explicit":
        raise SdkError(f"sdk/context.py: tool: {label}: key_scope 'explicit' needs effect_id=")
    if tool_key.source is None:
        if ctx._runtime._security.journal_in_use and not ctx._runtime._security.volatile_journal:
            raise EffectKeyRequired(unkeyed_message("sdk/context.py: tool", [label]))
        return next(effect_ids_for(ctx, label))
    bound = registered._signature.bind(*args, **kwargs)
    bound.apply_defaults()
    arguments = dict(bound.arguments)
    source = tool_key.source
    value = arguments[source] if isinstance(source, str) else source(arguments)
    text = _key_text(label, value)
    if not tool_key.plain:
        text = key_digest(text)
    if tool_key.scope == "global":
        return f"{label}:{text}"
    return f"{ctx.run_id}:{label}:{text}"


def unkeyed_message(prefix: str, labels: Iterable[str]) -> str:
    return (
        f"{prefix}: {', '.join(labels)} declare no key or key_scope='explicit' "
        "but the effect journal is durable; declare register(..., key=...) or "
        "key_scope='explicit' and pass effect_id="
    )


def require_tool_keys(registered: Iterable[Any]) -> None:
    labels: list[str] = []
    for function in registered:
        spec = node_spec_of(function)
        tool_key = getattr(function, "tool_key", None)
        if spec is None or spec.route is None or tool_key is None:
            continue
        if tool_key.source is None and tool_key.scope is None:
            _, resource, action = spec.route
            labels.append(f"{resource}.{action}")
    if labels:
        raise EffectKeyRequired(unkeyed_message("sdk/runtime.py: registered", labels))
