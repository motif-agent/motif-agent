import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tystio.agent.app.posture import PostureRefused, TraceSetup
from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.ext.integrations.otel.export import span_file_provider
from tystio.agent.ext.integrations.otel.loader import OtelUnavailable
from tystio.agent.sdk.errors import SdkError, install_hint

SPAN_FILE_NAME = "spans.jsonl"
MODULE = "app/trace.py"
FALLBACK_SPAN_PATH = ".tystio/spans.jsonl"
SDK_HINT = (
    f"{MODULE}: trace: opentelemetry-sdk is not installed, so spans are not recorded; "
    f"{install_hint('otel-file')}. "
    "tystio-agent trace can still show a run from the audit log."
)

EXPECTED = "True, False, None, a file path or a TracerProvider"


class _Hint:
    shown = False


def _hint_once() -> None:
    if not _Hint.shown:
        _Hint.shown = True
        print(SDK_HINT, file=sys.stderr)


def _is_provider(value: object) -> bool:
    return callable(getattr(value, "get_tracer", None))


def _default_path(audit_path: Path | None, *, audit_given: bool) -> Path | None:
    if audit_path is not None:
        return audit_path.parent / SPAN_FILE_NAME
    return Path(FALLBACK_SPAN_PATH) if audit_given else None


def _brings_own_tracing(options: Mapping[str, Any]) -> bool:
    observers = options.get("observers") or ()
    return options.get("trace_link") is not None or any(
        isinstance(observer, OtelBridge) for observer in observers
    )


def _file_bridge(path: Path) -> TraceSetup:
    try:
        provider = span_file_provider(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return TraceSetup(OtelBridge(provider, capture_bodies=False), path)
    except OtelUnavailable:
        _hint_once()
        return TraceSetup()


def _provider_bridge(provider: Any) -> TraceSetup:
    try:
        return TraceSetup(OtelBridge(provider, capture_bodies=False))
    except OtelUnavailable:
        _hint_once()
        return TraceSetup()


def development_trace(
    trace: object,
    *,
    audit_path: Path | None,
    audit_given: bool,
    runtime_options: Mapping[str, Any],
) -> TraceSetup:
    if trace is None or trace is False:
        return TraceSetup()
    explicit = trace is not True
    if _brings_own_tracing(runtime_options):
        if explicit:
            raise SdkError(
                f"{MODULE}: trace: runtime_options already carries a trace_link or an "
                "OtelBridge observer; pass trace=None or drop it from runtime_options"
            )
        return TraceSetup()
    if trace is True:
        default = _default_path(audit_path, audit_given=audit_given)
        return TraceSetup() if default is None else _file_bridge(default)
    if isinstance(trace, str | os.PathLike):
        return _file_bridge(Path(trace))
    if _is_provider(trace):
        return _provider_bridge(trace)
    raise SdkError(f"{MODULE}: trace: {trace!r} must be one of {EXPECTED}")


def secure_trace(trace: object, runtime_options: Mapping[str, Any]) -> TraceSetup:
    if trace is None:
        return TraceSetup()
    if not _is_provider(trace):
        raise PostureRefused(
            f"{MODULE}: trace: the secure posture takes only a TracerProvider (for example an "
            "OTLP exporter); file span recording is for App.development()"
        )
    if _brings_own_tracing(runtime_options):
        raise SdkError(
            f"{MODULE}: trace: runtime_options already carries a trace_link or an OtelBridge "
            "observer; pass trace=None or drop it from runtime_options"
        )
    return _provider_bridge(trace)


def with_trace(options: dict[str, Any], setup: TraceSetup) -> dict[str, Any]:
    if setup.bridge is None:
        return options
    merged = dict(options)
    merged["observers"] = [*(options.get("observers") or ()), setup.bridge]
    merged["trace_link"] = setup.bridge
    return merged
