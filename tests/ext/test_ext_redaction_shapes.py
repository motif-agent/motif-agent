import base64
import gc
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.ext.integrations.otel.decorator import observe
from tystio.agent.ext.integrations.otel.mapping import INPUT_ATTRIBUTE, OUTPUT_ATTRIBUTE
from tystio.agent.ext.redaction import AMBIGUOUS_JSON, WITHHELD, observable
from tystio.agent.kernel.audit import AuditEvent, AuditEventType

REQUEST: dict[str, Any] = {
    "url": "https://api.example/v1",
    "headers": {"Authorization": "Bearer SECRET-TOKEN", "Content-Type": "application/json"},
    "query": {"api_key": "SECRET-KEY", "n": "2"},
}
PASSWORD = 'pa"ss\\word'


def hide(text: str) -> str:
    return text.replace(PASSWORD, "[pw]")


def memory() -> tuple[TracerProvider, InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter


def nested(levels: int) -> Any:
    value: Any = "x"
    for _ in range(levels):
        value = [value]
    return value


def test_strict_json_keeps_safe_headers_and_withholds_credential_query_values() -> None:
    assert json.loads(observable(json.dumps(REQUEST), max_chars=4096)) == {
        "url": "https://api.example/v1",
        "headers": {"Content-Type": "application/json"},
        "query": {"api_key": WITHHELD, "n": "2"},
    }


@pytest.mark.parametrize(
    "document",
    [
        json.dumps({**REQUEST, "score": float("nan")}),
        json.dumps({**REQUEST, "score": float("inf")}),
        json.dumps(REQUEST)[:-1] + ', "n": 1, "n": 2}',
        json.dumps({**REQUEST, "deep": nested(300)}),
    ],
    ids=["nan", "infinity", "repeated-key", "deep-nesting"],
)
def test_json_that_strict_reading_refuses_is_withheld_whole(document: str) -> None:
    assert observable(document, max_chars=4096) == AMBIGUOUS_JSON
    assert observable(document.encode(), max_chars=4096) == AMBIGUOUS_JSON


def test_text_that_is_not_json_is_still_recorded_after_redaction() -> None:
    assert (
        observable(f"login failed for {PASSWORD}", hide, max_chars=100) == "login failed for [pw]"
    )


@pytest.mark.parametrize(
    ("query", "shown"),
    [
        ("api_key=SECRET-KEY&n=2", f"api_key={WITHHELD}&n=2"),
        ("?n=2&access%5Ftoken=SECRET-KEY", f"?n=2&access%5Ftoken={WITHHELD}"),
        ("weather in seoul", "weather in seoul"),
        ([{"name": "api_key", "value": "SECRET-KEY"}], [WITHHELD]),
        ([["api_key", "SECRET-KEY", "x"], ["n", "2"]], [WITHHELD, ["n", "2"]]),
        (["api_key=SECRET-KEY"], [WITHHELD]),
        ([["token", "SECRET-KEY"]], [["token", WITHHELD]]),
    ],
)
def test_a_query_in_any_shape_never_shows_a_credential_value(query: Any, shown: Any) -> None:
    recorded = observable(json.dumps({"query": query}), max_chars=4096)
    assert "SECRET-KEY" not in recorded
    assert json.loads(recorded) == {"query": shown}


def test_top_level_strings_and_object_keys_are_redacted_before_they_are_escaped() -> None:
    assert observable(json.dumps(f"login with {PASSWORD}"), hide, max_chars=100) == (
        '"login with [pw]"'
    )
    assert observable(json.dumps({PASSWORD: {PASSWORD: 1}}), hide, max_chars=100) == (
        '{"[pw]": {"[pw]": 1}}'
    )


def test_a_reply_body_that_strict_reading_refuses_is_withheld() -> None:
    body = base64.b64encode(b'{"headers": {"set-cookie": "session=abc123"}, "a": NaN}').decode()
    reply = {"status": 200, "headers": [["set-cookie", "session=abc123"]], "body": body}
    assert json.loads(observable(json.dumps(reply), max_chars=4096)) == {
        "status": 200,
        "headers": [],
        "body": AMBIGUOUS_JSON,
    }


def test_observe_strips_headers_and_query_even_with_a_nan_argument() -> None:
    gc.collect()
    provider, exporter = memory()

    @observe(tracer_provider=provider, capture_input=True, capture_output=True)
    def fetch(headers: dict[str, str], query: dict[str, str], score: float) -> tuple[float, str]:
        return float("-inf"), "done"

    fetch(REQUEST["headers"], REQUEST["query"], float("nan"))
    (span,) = exporter.get_finished_spans()
    attributes = dict(span.attributes or {})
    assert json.loads(str(attributes[INPUT_ATTRIBUTE])) == {
        "headers": {"Content-Type": "application/json"},
        "query": {"api_key": WITHHELD, "n": "2"},
        "score": "nan",
    }
    assert attributes[OUTPUT_ATTRIBUTE] == '["-inf", "done"]'


@pytest.mark.parametrize(
    "reply",
    [
        b'{"headers": {"set-cookie": "session=abc123"}, "score": NaN}',
        b'{"headers": {"set-cookie": "session=abc123"}, "a": 1, "a": 1}',
    ],
)
def test_record_exchange_withholds_a_reply_that_strict_reading_refuses(reply: bytes) -> None:
    provider, exporter = memory()
    bridge = OtelBridge(provider, capture_bodies=True, record_calls=True)
    bridge.link("run", "op", None)
    bridge.record_exchange("run", "op", b"{}", reply, failure=None)
    for kind in (AuditEventType.RUN_STARTED, AuditEventType.RUN_COMPLETED):
        bridge.observe(
            AuditEvent(
                event_id="e",
                timestamp=datetime(2026, 1, 1, tzinfo=UTC),
                event_type=kind,
                run_id="run",
            )
        )
    recorded = [dict(span.attributes or {}) for span in exporter.get_finished_spans()]
    assert [a[OUTPUT_ATTRIBUTE] for a in recorded if OUTPUT_ATTRIBUTE in a] == [AMBIGUOUS_JSON]
    assert "abc123" not in json.dumps(recorded)


@pytest.mark.parametrize(
    "name",
    [
        "apiKey",
        "api_key",
        "X-Api-Key",
        "accesstoken",
        "client_secret",
        "Authorization",
        "password",
        "session_id",
        "APIKEY",
        "refresh-token",
        "sig",
    ],
)
def test_a_credential_named_key_is_withheld_by_its_word_parts(name: str) -> None:
    document = json.dumps({"outer": [{name: "s3cret"}]})
    assert json.loads(observable(document, max_chars=4096)) == {"outer": [{name: WITHHELD}]}


@pytest.mark.parametrize(
    "name", ["max_tokens", "author", "design", "tokens", "keyword", "authored_by", "signal"]
)
def test_a_name_that_only_contains_a_credential_part_is_kept(name: str) -> None:
    document = json.dumps({"outer": [{name: 7}]})
    assert json.loads(observable(document, max_chars=4096)) == {"outer": [{name: 7}]}
