from datetime import UTC, datetime
from typing import Any

from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.trace import StatusCode

from otel_support import SECRET, SpanHarness, attributes, crashing, top, undeclared
from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.ext.integrations.otel.mapping import span_family, span_name
from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.kernel.operation import MediationDenied

T = AuditEventType


def synthetic(kind: AuditEventType, **fields: Any) -> AuditEvent:
    return AuditEvent(
        event_id="e",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=kind,
        run_id="r",
        **fields,
    )


def parent_of(span: ReadableSpan, spans: list[ReadableSpan]) -> ReadableSpan | None:
    if span.parent is None:
        return None
    return next((s for s in spans if s.context.span_id == span.parent.span_id), None)


def by_node(spans: list[ReadableSpan], name: str, unit: str) -> ReadableSpan:
    [found] = [
        s
        for s in spans
        if attributes(s).get("tystio.unit") == unit
        and str(attributes(s).get("tystio.node_id", "")).endswith(name)
    ]
    return found


async def test_a_three_level_run_becomes_a_span_tree_with_distinct_names() -> None:
    h = SpanHarness()
    async with h.runtime.run("tree") as ctx:
        await top(ctx)
    spans = h.spans("tree")
    names = sorted(s.name.split(" ")[0] for s in spans)
    assert names.count("agent.run") == 1
    assert names.count("agent.invoke") == 3
    assert names.count("agent.delegate") == 1
    assert names.count("agent.block") == 1
    assert names.count("agent.verification") == 3
    assert names.count("agent.operation") == 2

    run = by_unit(spans, "run")
    root = by_node(spans, "top", "agent")
    middle = by_node(spans, "middle", "agent")
    inner = [s for s in spans if attributes(s).get("tystio.unit") == "agent"]
    assert len(inner) == 3
    assert parent_of(root, spans) is run
    assert parent_of(middle, spans) is root
    leaf = by_node(spans, "leaf", "agent")
    assert parent_of(leaf, spans) is middle
    research = by_node(spans, "research", "block")
    assert parent_of(research, spans) is leaf
    operations = [s for s in spans if attributes(s).get("tystio.unit") == "operation"]
    assert {s.name for s in operations} == {
        "agent.operation model_call:m.complete",
        "agent.operation tool_call:search.lookup",
    }
    assert all(parent_of(s, spans) is research for s in operations)
    verification = [s for s in spans if s.name.startswith("agent.verification")]
    assert {id(parent_of(s, spans)) for s in verification} == {id(root), id(middle), id(leaf)}


def by_unit(spans: list[ReadableSpan], unit: str) -> ReadableSpan:
    [found] = [s for s in spans if attributes(s).get("tystio.unit") == unit]
    return found


async def test_every_span_carries_the_tystio_identity_attributes() -> None:
    h = SpanHarness()
    async with h.runtime.run("ids") as ctx:
        await top(ctx)
    for span in h.spans("ids"):
        recorded = attributes(span)
        assert recorded["tystio.run_id"] == "ids"
        assert recorded["tystio.unit"] in {
            "run",
            "agent",
            "block",
            "delegate",
            "operation",
            "verification",
        }
        if recorded["tystio.unit"] != "run":
            assert recorded["tystio.node_id"].startswith("otel_support.")
            assert recorded["tystio.agent_id"] in {"top", "middle", "leaf"}
    delegate = by_unit(h.spans("ids"), "delegate")
    assert delegate.name == f"agent.delegate {attributes(delegate)['agent.attr.delegate']}"


async def test_the_release_decision_is_a_span_event_with_its_reason_and_dimensions() -> None:
    h = SpanHarness()
    async with h.runtime.run("released") as ctx:
        await top(ctx)
    leaf = by_node(h.spans("released"), "leaf", "agent")
    [release] = [e for e in leaf.events if e.name == "release.decided"]
    recorded = dict(release.attributes or {})
    assert recorded["tystio.decision"] == "release"
    assert recorded["tystio.reason_code"] == "ok"
    assert recorded["tystio.required_dimensions"] == "tree.ok"
    assert attributes(leaf)["tystio.release_decision"] == "release"
    run = by_unit(h.spans("released"), "run")
    assert attributes(run)["tystio.release_decision"] == "release"
    assert run.status.status_code is StatusCode.OK


async def test_a_blocked_run_is_an_error_trace_with_the_verifier_and_diagnostic_codes() -> None:
    h = SpanHarness(failing_check=True)
    async with h.runtime.run("blocked") as ctx:
        result = await top(ctx)
    assert result.decision.value == "block"
    spans = h.spans("blocked")
    run = by_unit(spans, "run")
    assert run.status.status_code is StatusCode.ERROR
    assert run.status.description == "block"
    assert attributes(run)["tystio.release_decision"] == "block"
    assert attributes(run)["tystio.release_reason_code"] == "failed:tree.ok"
    verification = [s for s in spans if s.name.startswith("agent.verification")]
    assert len(verification) == 3
    for span in verification:
        recorded = attributes(span)
        assert recorded["tystio.verifier_id"] == "tree-ok"
        assert recorded["tystio.decision"] == "fail"
        assert recorded["tystio.diagnostic_codes"] == "too_rude,too_loud"
        assert span.status.status_code is StatusCode.ERROR
        assert span.status.description == "too_rude,too_loud"
    root = by_node(spans, "top", "agent")
    [release] = [e for e in root.events if e.name == "release.decided"]
    assert dict(release.attributes or {})["tystio.decision"] == "block"


async def test_a_passing_verification_records_the_verifier_and_the_verdict() -> None:
    h = SpanHarness()
    async with h.runtime.run("passing") as ctx:
        await top(ctx)
    for span in h.named("agent.verification"):
        recorded = attributes(span)
        assert recorded["tystio.verifier_id"] == "tree-ok"
        assert recorded["tystio.decision"] == "pass"
        assert span.status.status_code is StatusCode.OK


async def test_a_failed_call_names_the_reason_code_and_never_the_message() -> None:
    h = SpanHarness()
    raised: list[Exception] = []
    try:
        async with h.runtime.run("crash") as ctx:
            await crashing(ctx)
    except Exception as error:
        raised.append(error)
    assert raised
    spans = h.spans("crash")
    failed = [s for s in spans if s.status.status_code is StatusCode.ERROR]
    assert failed
    for span in failed:
        assert SECRET not in (span.status.description or "")
        assert SECRET not in repr(attributes(span))
        assert all(SECRET not in repr(dict(e.attributes or {})) for e in span.events)
    invoke = by_node(spans, "crashing", "agent")
    assert invoke.status.description == type(raised[0]).__name__
    assert by_unit(spans, "run").status.status_code is StatusCode.ERROR


async def test_a_refused_delegation_is_an_error_operation_with_its_reason_code() -> None:
    h = SpanHarness()
    try:
        async with h.runtime.run("refused") as ctx:
            await undeclared(ctx)
    except MediationDenied:
        pass
    denied = [s for s in h.spans("refused") if s.name.startswith("agent.operation")]
    [refusal] = [s for s in denied if s.status.status_code is StatusCode.ERROR]
    assert refusal.status.description == "delegation_not_declared"
    assert attributes(refusal)["tystio.reason_code"] == "delegation_not_declared"


async def test_a_delegated_run_links_back_to_the_delegate_span_and_its_parent_run() -> None:
    h = SpanHarness()
    async with h.runtime.run("parent") as ctx:
        await top(ctx)
    delegate = by_unit(h.spans("parent"), "delegate")
    child = by_unit(h.spans("parent~leaf.1"), "run")
    assert attributes(child)["tystio.parent_run"] == "parent"
    [link] = child.links
    assert link.context.span_id == delegate.context.span_id
    assert link.context.trace_id == delegate.context.trace_id
    assert child.parent is None
    assert child.context.trace_id != delegate.context.trace_id
    parent_run = by_unit(h.spans("parent"), "run")
    assert "tystio.parent_run" not in attributes(parent_run)
    assert not parent_run.links


def test_a_block_event_without_a_unit_attribute_stays_a_block() -> None:
    plain = synthetic(T.BLOCK_STARTED, operation_id="b", node_id="n")
    assert span_family(plain) == "agent.block"
    agent_event = synthetic(
        T.BLOCK_STARTED, operation_id="b", node_id="n", attributes={"unit": "agent"}
    )
    assert span_family(agent_event) == "agent.invoke"
    assert span_name("agent.invoke", agent_event) == "agent.invoke n"
    delegate = synthetic(
        T.BLOCK_COMPLETED, operation_id="b", node_id="n", attributes={"unit": "delegate"}
    )
    assert span_family(delegate) == "agent.delegate"
    assert span_name("agent.delegate", delegate) == "agent.delegate n"
    assert span_family(synthetic(T.RELEASE_DECIDED)) is None
    unknown = synthetic(T.BLOCK_STARTED, attributes={"unit": "something"})
    assert span_family(unknown) == "agent.block"


def test_a_child_run_without_a_recorded_delegation_links_to_the_parent_run_span() -> None:
    h = SpanHarness()
    bridge: OtelBridge = h.bridge
    bridge.observe(synthetic(T.RUN_STARTED))
    child = AuditEvent(
        event_id="e",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=T.RUN_STARTED,
        run_id="child",
        attributes={"parent_run": "r"},
    )
    bridge.observe(child)
    bridge.observe(synthetic(T.RUN_COMPLETED, decision="release"))
    bridge.observe(
        AuditEvent(
            event_id="e",
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            event_type=T.RUN_COMPLETED,
            run_id="child",
            decision="release",
        )
    )
    [linked] = [s for s in h.spans("child") if s.links]
    [parent] = h.spans("r")
    assert linked.links[0].context.span_id == parent.context.span_id


def test_a_verification_event_without_an_open_span_still_makes_a_span() -> None:
    h = SpanHarness()
    bridge: OtelBridge = h.bridge
    bridge.observe(synthetic(T.RUN_STARTED))
    bridge.observe(
        synthetic(
            T.VERIFICATION_COMPLETED,
            operation_id="v",
            target="d",
            decision="fail",
            attributes={"verifier_id": "x", "diagnostic_codes": ""},
        )
    )
    bridge.observe(synthetic(T.RUN_COMPLETED, decision="release"))
    [verification] = h.named("agent.verification")
    assert verification.status.description == "fail"
