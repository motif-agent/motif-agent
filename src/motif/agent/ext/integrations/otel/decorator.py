import functools
import inspect
import json
import math
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from motif.agent.core.checks import require_count
from motif.agent.ext.integrations.otel import _scope
from motif.agent.ext.integrations.otel.loader import load_api
from motif.agent.ext.integrations.otel.mapping import (
    INPUT_ATTRIBUTE,
    INSTRUMENTATION_NAME,
    OUTPUT_ATTRIBUTE,
)
from motif.agent.ext.redaction import Redactor, observable
from motif.agent.sdk.audit.emitter import FailureTally

if TYPE_CHECKING:
    from opentelemetry.trace import Span, TracerProvider

MODULE = "ext/integrations/otel/decorator.py"

DEFAULT_MAX_VALUE_CHARS = _scope.DEFAULT_MAX_VALUE_CHARS
CONTEXT_PARAMETER = "ctx"
DECORATOR_SITE = "observe"


def _strict_value(value: object, *, path: frozenset[int] = frozenset()) -> object:
    """The value with NaN and infinities as text, so it serializes to JSON with one reading."""
    if isinstance(value, float) and not math.isfinite(value):
        return repr(value)
    if not isinstance(value, dict | list | tuple):
        return value
    if id(value) in path:
        raise ValueError(f"{MODULE}: observe: value refers to itself")
    inner = path | {id(value)}
    if isinstance(value, dict):
        return {key: _strict_value(item, path=inner) for key, item in value.items()}
    return [_strict_value(item, path=inner) for item in value]


def _value_text(value: object, redactors: tuple[Redactor | None, ...], max_chars: int) -> str:
    text = json.dumps(_strict_value(value), ensure_ascii=False, default=repr, allow_nan=False)
    return observable(text, *redactors, max_chars=max_chars)


@dataclass(frozen=True)
class _Capture:
    inputs: bool
    outputs: bool
    redactors: tuple[Redactor | None, ...]


def _tracer_for(trace: Any, active: _scope.ActiveBridge | None, provider: Any) -> Any:
    if provider is not None:
        return trace.get_tracer(INSTRUMENTATION_NAME, tracer_provider=provider)
    if active is not None:
        return active.tracer
    return trace.get_tracer(INSTRUMENTATION_NAME)


def _capture_of(
    active: _scope.ActiveBridge | None, *, capture_input: bool | None, capture_output: bool | None
) -> _Capture:
    """Bodies are recorded only where the bridge allows them; inside a bridge, by default."""
    if active is None:
        allowed, redactors = _scope.policy_without_context()
    else:
        allowed, redactors = active.capture_bodies, (active.redact,)
    by_default = active is not None
    return _Capture(
        inputs=allowed and (by_default if capture_input is None else capture_input),
        outputs=allowed and (by_default if capture_output is None else capture_output),
        redactors=tuple(redactors),
    )


def observe[**P, R](  # noqa: C901 -- nested wrappers count here; each piece is small
    name: str | None = None,
    *,
    attributes: Mapping[str, str] | None = None,
    capture_input: bool | None = None,
    capture_output: bool | None = None,
    redact: Callable[[str], str] | None = None,
    max_chars: int = DEFAULT_MAX_VALUE_CHARS,
    tracer_provider: "TracerProvider | None" = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    require_count(f"{MODULE}: observe", "max_chars", max_chars, at_least=1)
    _, trace = load_api()
    fixed_attributes = dict(attributes or {})

    def decorate(  # noqa: C901 -- the sync and async wrappers it builds count here
        function: Callable[P, R],
    ) -> Callable[P, R]:
        signature = inspect.signature(function)
        observed_name = name or function.__name__
        failures = FailureTally(MODULE, __name__)

        def record(
            span: "Span",
            key: str,
            value: Callable[[], object],
            bridge_redactors: tuple[Redactor | None, ...],
        ) -> None:
            try:
                text = _value_text(value(), (redact, *bridge_redactors), max_chars)
                span.set_attribute(key, text)
            except Exception as error:  # noqa: BLE001 -- telemetry failures are recorded, never raised into the run
                failures.record(f"{DECORATOR_SITE}: {observed_name}", key, error)

        def arguments(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            return {k: v for k, v in bound.arguments.items() if k != CONTEXT_PARAMETER}

        @contextmanager
        def observed(
            args: tuple[Any, ...], kwargs: dict[str, Any]
        ) -> Iterator[Callable[[object], None]]:
            active = _scope.current()
            tracer = _tracer_for(trace, active, tracer_provider)
            capture = _capture_of(
                active, capture_input=capture_input, capture_output=capture_output
            )
            inputs, outputs, bridge_redactors = capture.inputs, capture.outputs, capture.redactors
            with tracer.start_as_current_span(
                observed_name, record_exception=False, set_status_on_exception=False
            ) as span:
                span.set_attributes(fixed_attributes)
                if inputs:
                    record(span, INPUT_ATTRIBUTE, lambda: arguments(args, kwargs), bridge_redactors)

                def finish(result: object) -> None:
                    if outputs:
                        record(span, OUTPUT_ATTRIBUTE, lambda: result, bridge_redactors)

                try:
                    yield finish
                except Exception as error:
                    span.set_status(trace.StatusCode.ERROR, type(error).__name__)
                    raise

        if inspect.iscoroutinefunction(function):

            @functools.wraps(function)
            async def run_async(*args: P.args, **kwargs: P.kwargs) -> Any:
                with observed(args, kwargs) as finish:
                    result = await function(*args, **kwargs)
                    finish(result)
                    return result

            return cast(Callable[P, R], run_async)

        @functools.wraps(function)
        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            with observed(args, kwargs) as finish:
                result = function(*args, **kwargs)
                finish(result)
                return result

        return run

    return decorate


__all__ = ["observe"]
