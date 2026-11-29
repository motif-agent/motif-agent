import functools
from typing import Any

import pytest

from motif.agent.core.kernel import Route
from motif.agent.devtools import CandidateReport, Slot, check_candidate
from motif.agent.devtools.slots import (
    SEMANTIC_EQUIVALENCE_NOTE,
    implementation_of,
    route_slot,
    route_slot_kind,
    verifier_slot,
    version_of,
)
from motif.agent.sdk import (
    MODEL_ACTION,
    Operation,
    OperationKind,
    Runtime,
    Verdict,
    VerificationCalls,
    register,
    verifier,
)
from motif.agent.sdk.nodes import NODE_SPEC_ATTRIBUTE, NodeKind, NodeSpec

TONE = "demo.tone"
MODEL_ROUTE: Route = (OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION)
TOOL_ROUTE: Route = (OperationKind.TOOL_CALL, "documents", "search")
NOT_CALLABLE = (
    "The object is not callable. It must be async __call__(content: bytes, operation: Operation)."
)
NOT_COROUTINE = (
    "The call is not a coroutine. It must be async __call__(content: bytes, operation: Operation)."
)
WRONG_ARITY = (
    "It must take content and operation as two positional arguments "
    "(adapters are called with content: bytes, operation: Operation)."
)


async def echo(request: dict[str, Any]) -> dict[str, Any]:
    return request


class Polite:
    verifier_id = "polite"
    verifier_version = "1"
    dimension_id = TONE

    async def verify(self, calls: VerificationCalls, subject: Any, evidence: Any) -> Verdict:
        return Verdict.PASS


@pytest.fixture(scope="module")
def runtime() -> Runtime:
    return Runtime.development(models={"chat-model": echo}, verifiers=[Polite()])


def problems(report: CandidateReport) -> list[str]:
    assert report.diagnostics[-1] == SEMANTIC_EQUIVALENCE_NOTE
    return list(report.diagnostics[:-1])


# --- slots ----------------------------------------------------------------------------------


def test_route_slots_are_named_after_the_route() -> None:
    assert route_slot(MODEL_ROUTE) == Slot(
        "model_call:chat-model.complete",
        "model",
        "model_call:chat-model.complete",
        route=MODEL_ROUTE,
    )
    assert route_slot_kind(TOOL_ROUTE) == "tool"
    assert route_slot_kind((OperationKind.INVOKE, "facts", "find")) == "invoke"
    assert verifier_slot(TONE) == Slot("verifier:demo.tone", "verifier", TONE, dimension=TONE)


def test_implementations_and_versions_are_named() -> None:
    assert implementation_of(echo) == f"{__name__}.echo"
    assert implementation_of(Polite) == f"{__name__}.Polite"
    assert implementation_of(Polite()) == f"{__name__}.Polite"
    assert version_of(Polite()) == "1"

    class Versioned:
        version = "7"

    class Blank:
        verifier_version = ""

    assert version_of(Versioned()) == "7"
    assert version_of(Blank()) is None
    assert version_of(echo) is None


# --- adapters -------------------------------------------------------------------------------


async def good_adapter(content: bytes, operation: Operation) -> bytes:
    return content


async def text_adapter(content: str, operation: Operation) -> str:
    return content


async def three_arguments(content: bytes, operation: Operation, extra: int) -> bytes:
    return content


def sync_adapter(content: bytes, operation: Operation) -> bytes:
    return content


class CallableAdapter:
    version = "2"

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        return content


class SyncCallable:
    def __call__(self, content: bytes, operation: Operation) -> bytes:
        return content


class NoCall:
    pass


def test_a_matching_coroutine_function_is_compatible(runtime: Runtime) -> None:
    report = check_candidate(route_slot(MODEL_ROUTE), good_adapter, runtime)
    assert report.compatible is True
    assert problems(report) == [
        "It meets the adapter call contract (content: bytes, operation: Operation → bytes) "
        "of the model_call:chat-model.complete route."
    ]
    assert report.snippet == 'adapters={("model_call", "chat-model", "complete"): good_adapter}'


def test_an_adapter_instance_and_class_are_compatible(runtime: Runtime) -> None:
    slot = route_slot(MODEL_ROUTE)
    instance = check_candidate(slot, CallableAdapter(), runtime)
    assert instance.compatible is True
    assert instance.snippet == (
        'adapters={("model_call", "chat-model", "complete"): CallableAdapter()}'
    )
    klass = check_candidate(slot, CallableAdapter, runtime)
    assert klass.compatible is True
    assert klass.snippet == instance.snippet


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        (object(), NOT_CALLABLE),
        (NoCall, NOT_CALLABLE),
        (sync_adapter, NOT_COROUTINE),
        (SyncCallable(), NOT_COROUTINE),
        (len, NOT_COROUTINE),
        (three_arguments, WRONG_ARITY),
    ],
    ids=["object", "class-without-call", "function", "instance", "builtin", "arity"],
)
def test_a_candidate_that_breaks_the_call_contract_is_refused(
    runtime: Runtime, candidate: object, expected: str
) -> None:
    report = check_candidate(route_slot(MODEL_ROUTE), candidate, runtime)
    assert report.compatible is False
    assert report.snippet is None
    assert problems(report) == [expected]


def test_the_content_and_return_types_must_be_bytes(runtime: Runtime) -> None:
    report = check_candidate(route_slot(MODEL_ROUTE), text_adapter, runtime)
    assert report.compatible is False
    assert problems(report) == [
        "The content argument is not typed bytes (<class 'str'>).",
        "The return type is not bytes (<class 'str'>).",
    ]


def test_string_and_missing_annotations_are_accepted(runtime: Runtime) -> None:
    async def untyped(content, operation):  # type: ignore[no-untyped-def]
        return content

    async def quoted(content: "bytes", operation: Operation) -> "bytes":
        return content

    for candidate in (untyped, quoted):
        assert check_candidate(route_slot(MODEL_ROUTE), candidate, runtime).compatible


def test_an_unreadable_signature_is_refused(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    import inspect

    def unreadable(target: Any) -> inspect.Signature:
        raise ValueError("no signature")

    monkeypatch.setattr(inspect, "signature", unreadable)
    report = check_candidate(route_slot(MODEL_ROUTE), good_adapter, runtime)
    assert problems(report) == ["The call signature cannot be read."]


def test_a_partial_adapter_is_checked_through_the_partial(runtime: Runtime) -> None:
    async def prefixed(prefix: bytes, content: bytes, operation: Operation) -> bytes:
        return prefix + content

    report = check_candidate(route_slot(MODEL_ROUTE), functools.partial(prefixed, b">"), runtime)
    assert report.compatible is True


@pytest.mark.xfail(
    strict=True,
    reason="slots.py:236-240 _constructor_text renders a functools.partial candidate as "
    "'partial()', which is not a usable snippet",
)
def test_a_partial_adapter_snippet_is_usable(runtime: Runtime) -> None:
    async def prefixed(prefix: bytes, content: bytes, operation: Operation) -> bytes:
        return prefix + content

    report = check_candidate(route_slot(MODEL_ROUTE), functools.partial(prefixed, b">"), runtime)
    assert report.snippet is not None
    assert "partial()" not in report.snippet


# --- registered tools -----------------------------------------------------------------------


@register("documents", "search")
async def search(query: str) -> dict[str, Any]:
    return {"hits": [query]}


def test_a_registered_tool_for_its_route_is_compatible(runtime: Runtime) -> None:
    slot = route_slot(TOOL_ROUTE)
    for candidate in (search, search.adapter):
        report = check_candidate(slot, candidate, runtime)
        assert report.compatible is True
        assert report.snippet == "registered=[search]"
        assert problems(report)[0].endswith("of the tool_call:documents.search route.")


def test_a_registered_tool_for_another_route_is_refused(runtime: Runtime) -> None:
    report = check_candidate(
        route_slot((OperationKind.TOOL_CALL, "documents", "drop")), search, runtime
    )
    assert report.compatible is False
    assert problems(report) == [
        "The declared route tool_call:documents.search differs from the slot route "
        "tool_call:documents.drop."
    ]


def test_a_tool_node_without_an_adapter_is_checked_for_its_route(runtime: Runtime) -> None:
    class Marked:
        async def __call__(self, content: bytes, operation: Operation) -> bytes:
            return content

    marked = Marked()
    spec = NodeSpec(NodeKind.REGISTERED, "x.marked", "marked", route=TOOL_ROUTE)
    setattr(marked, NODE_SPEC_ATTRIBUTE, spec)
    matching = check_candidate(route_slot(TOOL_ROUTE), marked, runtime)
    assert matching.compatible is True
    other = check_candidate(route_slot((OperationKind.TOOL_CALL, "x", "y")), marked, runtime)
    assert problems(other) == [
        "The declared route tool_call:documents.search differs from the slot route tool_call:x.y."
    ]


# --- verifiers ------------------------------------------------------------------------------


class Kinder(Polite):
    verifier_id = "kinder"


def test_a_well_formed_verifier_is_compatible(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot(TONE), Kinder(), runtime)
    assert report.compatible is True
    assert problems(report) == ["It declares the dimension demo.tone."]
    assert report.snippet == "verifiers=[Kinder()]"


def test_a_verifier_class_is_checked_like_an_instance(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot(TONE), Kinder, runtime)
    assert report.compatible is True
    assert report.snippet == "verifiers=[Kinder()]"


def test_a_verifier_with_a_registered_identity_is_a_duplicate(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot(TONE), Polite(), runtime)
    assert report.compatible is True
    assert problems(report) == [
        "It declares the dimension demo.tone.",
        "Its identity (verifier_id, verifier_version, dimension_id) matches a registered "
        "verifier. The runtime refuses both as duplicates, so it can only replace the existing "
        "verifier.",
    ]


def test_a_verifier_without_identity_or_verify_is_refused(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot(TONE), object(), runtime)
    assert report.compatible is False
    assert report.snippet is None
    assert problems(report) == [
        "The verifier_id attribute is missing or an empty string.",
        "The verifier_version attribute is missing or an empty string.",
        "The dimension_id attribute is missing or an empty string.",
        "It has no verify method.",
    ]


def test_a_verifier_for_another_or_unknown_dimension_is_refused(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot("demo.unknown"), Kinder(), runtime)
    assert problems(report) == [
        "The declared dimension demo.tone differs from the slot dimension demo.unknown.",
        "The dimension demo.unknown is not registered in the dimension registry.",
    ]


class SyncVerify(Polite):
    verifier_id = "sync"

    def verify(self, calls: Any, subject: Any, evidence: Any) -> Verdict:  # type: ignore[override]
        return Verdict.PASS


class ShortVerify(Polite):
    verifier_id = "short"

    async def verify(self, calls: Any) -> Verdict:  # type: ignore[override]
        return Verdict.PASS


class NotCallableVerify(Polite):
    verifier_id = "attribute"
    verify = "not a method"  # type: ignore[assignment]


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        (
            SyncVerify(),
            "verify is not a coroutine. It must be async def verify(calls, subject, evidence).",
        ),
        (ShortVerify(), "verify must take three arguments: calls, subject, evidence."),
        (ShortVerify, "verify must take three arguments: calls, subject, evidence."),
        (NotCallableVerify(), "It has no verify method."),
    ],
    ids=["sync", "short-instance", "short-class", "not-callable"],
)
def test_the_verify_method_must_match_the_protocol(
    runtime: Runtime, candidate: object, expected: str
) -> None:
    report = check_candidate(verifier_slot(TONE), candidate, runtime)
    assert report.compatible is False
    assert problems(report) == [expected]


@verifier(TONE, verifier_id="decorated")
def decorated_tone(subject: Any, evidence: Any) -> Verdict:
    return Verdict.PASS


def test_a_decorated_verifier_is_compatible(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot(TONE), decorated_tone, runtime)
    assert report.compatible is True
    assert problems(report) == ["It declares the dimension demo.tone."]


@pytest.mark.xfail(
    strict=True,
    reason="slots.py:236-240 _constructor_text names the FunctionVerifier class, so a @verifier "
    "candidate gets the snippet 'verifiers=[FunctionVerifier()]' instead of its own name",
)
def test_a_decorated_verifier_snippet_names_the_function(runtime: Runtime) -> None:
    report = check_candidate(verifier_slot(TONE), decorated_tone, runtime)
    assert report.snippet == "verifiers=[decorated_tone]"


@pytest.mark.xfail(
    strict=True,
    reason="slots.py:61-67 implementation_of falls back to type(value) for a FunctionVerifier, "
    "so every @verifier shows up as motif.agent.sdk.decorators.FunctionVerifier",
)
def test_a_decorated_verifier_is_named_after_its_function() -> None:
    assert implementation_of(decorated_tone) == f"{__name__}.decorated_tone"


def test_a_compatible_candidate_for_a_slot_without_a_route_has_no_snippet(
    runtime: Runtime,
) -> None:
    report = check_candidate(Slot("custom", "tool", "custom"), good_adapter, runtime)
    assert report.compatible is True
    assert report.snippet is None
