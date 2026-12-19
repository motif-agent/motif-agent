import functools
import inspect
import json
import math
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from tystio.agent.ext.integrations.otel import _scope
from tystio.agent.ext.integrations.otel.loader import load_api
from tystio.agent.ext.integrations.otel.mapping import (
    INPUT_ATTRIBUTE,
    INSTRUMENTATION_NAME,
    OUTPUT_ATTRIBUTE,
)
from tystio.agent.ext.redaction import Redactor, observable
from tystio.agent.kernel.checks import require_count
from tystio.agent.sdk.audit.emitter import FailureTally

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


@dataclass(frozen=True)
class _ObserveOptions:
    attributes: Mapping[str, str]
    capture_input: bool | None
    capture_output: bool | None
    redact: Callable[[str], str] | None
    max_chars: int
    tracer_provider: Any


class _ObservedFunction:
    """The span settings of one decorated function, shared by its sync and async wrappers."""

    def __init__(
        self, function: Callable[..., Any], name: str | None, options: _ObserveOptions
    ) -> None:
        self._signature = inspect.signature(function)
        self._name = name or function.__name__
        self._options = options
        self._failures = FailureTally(MODULE, __name__)
        _, self._trace = load_api()

    def _record(
        self,
        span: "Span",
        key: str,
        value: Callable[[], object],
        bridge_redactors: tuple[Redactor | None, ...],
    ) -> None:
        options = self._options
        try:
            text = _value_text(value(), (options.redact, *bridge_redactors), options.max_chars)
            span.set_attribute(key, text)
        except Exception as error:  # noqa: BLE001 -- telemetry failures are recorded, never raised into the run
            self._failures.record(f"{DECORATOR_SITE}: {self._name}", key, error)

    def _arguments(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
        bound = self._signature.bind(*args, **kwargs)
        bound.apply_defaults()
        return {k: v for k, v in bound.arguments.items() if k != CONTEXT_PARAMETER}

    @contextmanager
    def span(
        self, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> Iterator[Callable[[object], None]]:
        options = self._options
        active = _scope.current()
        tracer = _tracer_for(self._trace, active, options.tracer_provider)
        capture = _capture_of(
            active, capture_input=options.capture_input, capture_output=options.capture_output
        )
        with tracer.start_as_current_span(
            self._name, record_exception=False, set_status_on_exception=False
        ) as span:
            span.set_attributes(dict(options.attributes))
            if capture.inputs:
                arguments = functools.partial(self._arguments, args, kwargs)
                self._record(span, INPUT_ATTRIBUTE, arguments, capture.redactors)

            def finish(result: object) -> None:
                if capture.outputs:
                    self._record(span, OUTPUT_ATTRIBUTE, lambda: result, capture.redactors)

            try:
                yield finish
            except Exception as error:
                span.set_status(self._trace.StatusCode.ERROR, type(error).__name__)
                raise


def _wrapped[**P, R](function: Callable[P, R], observed: _ObservedFunction) -> Callable[P, R]:
    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def run_async(*args: P.args, **kwargs: P.kwargs) -> Any:
            with observed.span(args, kwargs) as finish:
                result = await function(*args, **kwargs)
                finish(result)
                return result

        return cast(Callable[P, R], run_async)

    @functools.wraps(function)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with observed.span(args, kwargs) as finish:
            result = function(*args, **kwargs)
            finish(result)
            return result

    return run


def observe[**P, R](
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
    load_api()
    options = _ObserveOptions(
        dict(attributes or {}), capture_input, capture_output, redact, max_chars, tracer_provider
    )

    def decorate(function: Callable[P, R]) -> Callable[P, R]:
        return _wrapped(function, _ObservedFunction(function, name, options))

    return decorate


__all__ = ["observe"]
