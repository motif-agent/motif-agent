import base64
import gc
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from motif.agent import App
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.ext.integrations.otel.bridge import OtelBridge
from motif.agent.ext.integrations.otel.decorator import observe
from motif.agent.ext.integrations.otel.mapping import INPUT_ATTRIBUTE, OUTPUT_ATTRIBUTE
from motif.agent.ext.redaction import REDACTION_FAILED
from motif.agent.ext.replay.recording import Recorder, RecordingLedger, RecordVault

API = "https://api.example.com"
SECRET_REPLY = "patient John has HIV"


def hide(text: str) -> str:
    return text.replace("HIV", "***").replace("John", "[name]")


def memory() -> tuple[TracerProvider, InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter


def every_attribute(exporter: InMemorySpanExporter) -> str:
    spans = exporter.get_finished_spans()
    parts: list[Any] = [dict(s.attributes or {}) for s in spans]
    parts += [[dict(e.attributes or {}) for e in s.events] for s in spans]
    parts += [s.status.description for s in spans]
    return json.dumps(parts, ensure_ascii=False)


async def exchange(
    handler: Any,
    *,
    redact: Any = hide,
    path: str = "/v1/chat",
    body: Any = None,
) -> InMemorySpanExporter:
    provider, exporter = memory()
    bridge = OtelBridge(provider, capture_bodies=True, record_calls=True, redact=redact)
    app = App.development(
        banner=False,
        summary=False,
        trace=None,
        audit=None,
        runtime_options={"trace_link": bridge, "observers": [bridge]},
    )
    http = app.provider("llm", origins=[API], transport=httpx2.MockTransport(handler), kind="model")
    async with app.runtime.run("run-1") as ctx:
        async with http.client(ctx) as client:
            try:
                await client.post(API + path, json=body or {"messages": ["my name is John"]})
            except Exception:
                pass
    await app.aclose()
    return exporter


def text_reply(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={"content": SECRET_REPLY},
        headers={
            "set-cookie": "session=abc123",
            "authorization": "Bearer sk-upstream",
            "x-api-key": "sk-header",
            "x-request-id": "req-1",
        },
    )


async def test_a_bridge_reply_is_decoded_before_redaction_and_never_recorded_encoded() -> None:
    exporter = await exchange(text_reply)
    recorded = every_attribute(exporter)
    encoded = base64.b64encode(json.dumps({"content": SECRET_REPLY}).encode()).decode()
    assert "HIV" not in recorded
    assert "John" not in recorded
    assert encoded[:24] not in recorded
    assert "patient [name] has ***" in recorded
    (output,) = [
        str(s.attributes[OUTPUT_ATTRIBUTE])
        for s in exporter.get_finished_spans()
        if s.attributes and OUTPUT_ATTRIBUTE in s.attributes
    ]
    reply = json.loads(output)
    assert reply["body"] == {"content": "patient [name] has ***"}
    assert sorted(name for name, _ in reply["headers"]) == ["content-type", "x-request-id"]


async def test_headers_outside_the_allowlist_are_never_recorded() -> None:
    recorded = every_attribute(await exchange(text_reply))
    for secret in ("abc123", "sk-upstream", "sk-header", "set-cookie", "authorization"):
        assert secret not in recorded


async def test_a_body_that_is_not_text_is_replaced_by_a_marker() -> None:
    payload = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) + b"HIV"

    def binary(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=payload, headers={"content-type": "image/png"})

    recorded = every_attribute(await exchange(binary))
    assert f"[withheld: {len(payload)} bytes of image/png]" in recorded
    assert base64.b64encode(payload).decode()[:16] not in recorded
    assert "HIV" not in recorded


async def test_a_failing_redaction_records_a_marker_and_not_the_original() -> None:
    def broken(text: str) -> str:
        raise RuntimeError("redactor bug")

    recorded = every_attribute(await exchange(text_reply, redact=broken))
    assert REDACTION_FAILED in recorded
    assert "HIV" not in recorded
    assert "John" not in recorded
    assert "redactor bug" not in recorded


async def test_a_redaction_that_returns_no_text_also_fails_closed() -> None:
    recorded = every_attribute(await exchange(text_reply, redact=lambda text: None))
    assert REDACTION_FAILED in recorded
    assert "HIV" not in recorded


async def test_credential_query_parameters_lose_their_value() -> None:
    exporter = await exchange(text_reply, path="/v1/chat?key=AIza-secret&n=2")
    assert "AIza-secret" not in every_attribute(exporter)
    (sent,) = [
        json.loads(str(s.attributes[INPUT_ATTRIBUTE]))
        for s in exporter.get_finished_spans()
        if s.attributes and "origin" in str(s.attributes.get(INPUT_ATTRIBUTE, ""))
    ]
    assert sent["query"] == [["key", "[withheld]"], ["n", "2"]]


async def test_a_failed_call_records_only_the_exception_type() -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("could not reach host for patient John has HIV")

    recorded = every_attribute(await exchange(refuse))
    assert "ConnectError" in recorded
    assert "HIV" not in recorded
    assert "John" not in recorded


def test_record_exchange_withholds_text_that_is_not_utf8() -> None:
    provider, exporter = memory()
    bridge = OtelBridge(provider, capture_bodies=True, record_calls=True)
    bridge.link("run", "op", None)
    bridge.record_exchange("run", "op", b"\xffJohn\xfe", b'{"a": 1}', failure=None)
    bridge.observe(_event("run.started"))
    bridge.observe(_event("run.completed"))
    recorded = every_attribute(exporter)
    assert "[withheld: 6 bytes that are not UTF-8 text]" in recorded
    assert "John" not in recorded


def _event(kind: str) -> Any:
    from motif.agent.core.audit import AuditEvent, AuditEventType

    return AuditEvent(
        event_id="e",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=AuditEventType(kind),
        run_id="run",
    )


def test_observe_without_a_bridge_does_not_capture_values_by_default() -> None:
    provider, exporter = memory()

    @observe(tracer_provider=provider)
    def lookup(email: str, api_token: str) -> dict[str, str]:
        return {"ssn": "123-45-6789"}

    lookup("a@b.com", api_token="sk-live-SECRET")
    (span,) = exporter.get_finished_spans()
    attributes = dict(span.attributes or {})
    assert INPUT_ATTRIBUTE not in attributes
    assert OUTPUT_ATTRIBUTE not in attributes
    assert "sk-live-SECRET" not in every_attribute(exporter)


def test_observe_outside_a_bridge_context_does_not_capture_by_default_even_with_live_bridges() -> (
    None
):
    provider, exporter = memory()
    permissive = OtelBridge(provider, capture_bodies=True)

    @observe(tracer_provider=provider)
    def lookup(api_token: str) -> str:
        return api_token

    with ThreadPoolExecutor(1) as pool:
        pool.submit(lookup, "sk-live-SECRET").result()
    assert "sk-live-SECRET" not in every_attribute(exporter)
    del permissive


def test_observe_capture_is_an_explicit_opt_in_and_still_redacted() -> None:
    gc.collect()
    provider, exporter = memory()

    @observe(
        tracer_provider=provider,
        capture_input=True,
        capture_output=True,
        redact=lambda text: text.replace("sk-live-SECRET", "[key]"),
    )
    def lookup(text: str) -> str:
        return f"used {text}"

    lookup("sk-live-SECRET")
    (span,) = exporter.get_finished_spans()
    attributes = dict(span.attributes or {})
    assert json.loads(str(attributes[INPUT_ATTRIBUTE])) == {"text": "[key]"}
    assert attributes[OUTPUT_ATTRIBUTE] == '"used [key]"'


def test_observe_with_a_failing_redaction_records_a_marker() -> None:
    gc.collect()
    provider, exporter = memory()

    def broken(text: str) -> str:
        raise ValueError("nope")

    @observe(tracer_provider=provider, capture_input=True, redact=broken)
    def lookup(text: str) -> None:
        return None

    lookup("sk-live-SECRET")
    (span,) = exporter.get_finished_spans()
    assert dict(span.attributes or {})[INPUT_ATTRIBUTE] == REDACTION_FAILED


def test_observe_records_only_the_exception_type_as_status() -> None:
    provider, exporter = memory()

    @observe(tracer_provider=provider)
    def fails() -> None:
        raise ValueError("ssn 123-45-6789")

    with pytest.raises(ValueError):
        fails()
    (span,) = exporter.get_finished_spans()
    assert span.status.description == "ValueError"
    assert span.events == ()


ME = PrincipalRef("user", "u")
OPERATION = Operation(
    OperationKind.MODEL_CALL, PrincipalContext(ME, ME, ME, "t"), "llm", "complete", "0" * 64
)


@pytest.mark.parametrize(
    ("redact", "kept"),
    [(hide, "RuntimeError: patient [name] has ***"), (lambda t: 1 / 0, REDACTION_FAILED)],
)
async def test_a_recorder_redacts_the_failure_it_keeps(redact: Any, kept: str) -> None:
    def clock() -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC)

    vault = RecordVault(clock, timedelta(hours=1), frozenset({"replay"}))
    recorder = Recorder(vault, RecordingLedger(), clock, label="rec", redact=redact)

    async def failing(content: bytes, operation: Operation) -> bytes:
        raise RuntimeError(SECRET_REPLY)

    with pytest.raises(RuntimeError):
        await recorder.wrap(failing)(b"q", OPERATION)
    recording = vault.read("replay", "rec-1")
    assert recording is not None and recording.error == kept


def test_a_bridge_records_no_bodies_unless_capture_is_turned_on() -> None:
    provider, exporter = memory()
    bridge = OtelBridge(provider, record_calls=True)

    @observe()
    def step(name: str) -> str:
        return f"hello {name}"

    bridge.link("run", "op", None)
    with bridge.activate("run", "op"):
        step("John")
    bridge.record_exchange("run", "op", b'{"q": "John"}', b'{"a": "John"}', failure=None)
    bridge.observe(_event("run.started"))
    bridge.observe(_event("run.completed"))
    recorded = every_attribute(exporter)
    assert "John" not in recorded
    assert INPUT_ATTRIBUTE not in recorded
    assert OUTPUT_ATTRIBUTE not in recorded


def test_credential_named_values_are_withheld_before_the_caller_redaction() -> None:
    provider, exporter = memory()
    seen: list[str] = []

    def redact(text: str) -> str:
        seen.append(text)
        return text

    bridge = OtelBridge(provider, capture_bodies=True, record_calls=True, redact=redact)

    @observe()
    def connect(user: str, api_key: str, options: dict[str, Any]) -> dict[str, Any]:
        return {"user": user, "Session": "sess-OUT"}

    bridge.link("run", "op", None)
    with bridge.activate("run", "op"):
        connect(
            "ann",
            "sk-ARG",
            {
                "Authorization": "Bearer sk-HDR",
                "items": [{"client_secret": "cs-1", "n": 1}],
                "Password": "pw-1",
            },
        )
    request = json.dumps({"body": {"refresh_token": "rt-1", "prompt": "hi"}}).encode()
    bridge.record_exchange("run", "op", request, None, failure=None)
    bridge.observe(_event("run.started"))
    bridge.observe(_event("run.completed"))
    recorded = every_attribute(exporter)
    for secret in ("sk-ARG", "sk-HDR", "cs-1", "pw-1", "sess-OUT", "rt-1"):
        assert secret not in recorded
        assert not any(secret in text for text in seen)
    assert "ann" in recorded and '\\"n\\": 1' in recorded and "hi" in recorded
