import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from tystio.agent.ext.fileio import append_owned
from tystio.agent.ext.integrations.otel.loader import load_sdk
from tystio.agent.kernel.digest import strict_json

if TYPE_CHECKING:
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
    from opentelemetry.sdk.trace.export import SpanExportResult

MODULE = "ext/integrations/otel/export.py"

SPAN_LOCK_SECONDS = 0.25
HEX_PREFIX = "0x"
SPAN_CONTEXT_IDS = ("trace_id", "span_id")


def _bare_hex(value: object) -> object:
    return value.removeprefix(HEX_PREFIX) if isinstance(value, str) else value


def _bare_context(context: object) -> None:
    if isinstance(context, dict):
        for key in SPAN_CONTEXT_IDS:
            if key in context:
                context[key] = _bare_hex(context[key])


def span_line(span: "ReadableSpan") -> bytes:
    record = strict_json(span.to_json(indent=None))
    _bare_context(record.get("context"))
    record["parent_id"] = _bare_hex(record.get("parent_id"))
    for link in record.get("links") or ():
        if isinstance(link, dict):
            _bare_context(link.get("context"))
    return json.dumps(record, ensure_ascii=False).encode("utf-8") + b"\n"


class SpanFileExporter:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def export(self, spans: Sequence["ReadableSpan"]) -> "SpanExportResult":
        results: type[SpanExportResult] = load_sdk()[1].SpanExportResult
        lines: list[bytes] = []
        unreadable = 0
        for span in spans:
            try:
                lines.append(span_line(span))
            except (ValueError, RecursionError):
                unreadable += 1
        if unreadable:
            logging.getLogger(__name__).warning(
                "%s: export: %s: %d spans are not strict JSON and were left out",
                MODULE,
                self._path,
                unreadable,
            )
        try:
            if lines:
                self._append(b"".join(lines))
        except OSError:
            logging.getLogger(__name__).warning(
                "%s: export: %s: spans could not be written",
                MODULE,
                self._path,
                exc_info=True,
            )
            return results.FAILURE
        return results.FAILURE if unreadable else results.SUCCESS

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True

    def _append(self, lines: bytes) -> None:
        append_owned(self._path, lines, durable=False, lock_seconds=SPAN_LOCK_SECONDS)


def span_file_provider(path: str | Path) -> "SdkTracerProvider":
    trace, export = load_sdk()
    provider: SdkTracerProvider = trace.TracerProvider()
    provider.add_span_processor(export.SimpleSpanProcessor(cast(Any, SpanFileExporter(path))))
    return provider


__all__ = ["SPAN_LOCK_SECONDS", "SpanFileExporter", "span_file_provider", "span_line"]
