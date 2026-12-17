import enum
import importlib
import inspect
import types
import typing
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from hypothesis_support import examples
from motif.agent._surface import EXTENSION, PUBLIC
from motif.agent.core.signing import HmacVerifier, SignatureVerifier, Signer
from motif.agent.sdk import SdkError, register
from motif.agent.sdk.security.signing import HmacSigner

BLANK = st.text(alphabet=" \t\n\u3000", max_size=3)
FILLED = "x"
SAMPLE_TIME = datetime(2026, 1, 1, tzinfo=UTC)
SAMPLE_DEPTH = 3
BLANK_ALLOWED = {
    ("motif.agent.ext.storage.postgres.PostgresEffectJournal", "dsn"): (
        "an empty DSN connects with libpq's PG* environment defaults"
    ),
    ("motif.agent.core.assurance.receipt.Receipt", "tag"): "an unsigned receipt has no tag yet",
    (
        "motif.agent.core.assurance.receipt.SealedReceiptSet",
        "tag",
    ): "an unsigned set has no tag yet",
    ("motif.agent.core.policy.bundle.RelaxationApproval", "tag"): (
        "an unsigned approval has no tag yet"
    ),
    ("motif.agent.ext.replay.recording.RecordingEntry", "model_id"): (
        "a recorder that names no model records an empty model id"
    ),
    ("motif.agent.ext.replay.recording.RecordingEntry", "prompt_version"): (
        "a recorder that names no prompt version records an empty one"
    ),
    ("motif.agent.bridge.tools.DescribedTool", "description"): "free text a tool may leave empty",
    ("motif.agent.ext.integrations.mcp.McpTool", "description"): (
        "MCP servers may list a tool without a description"
    ),
    ("motif.agent.core.assurance.release.ReleaseResult", "reason"): (
        "free text; a release needs no reason"
    ),
    ("motif.agent.sdk.release.gate.GateResult", "reason"): "free text; a release needs no reason",
    ("motif.agent.sdk.release.streaming.StreamOutcome", "reason"): (
        "free text; a released stream needs no reason"
    ),
    ("motif.agent.sdk.security.config.ProtectionState", "detail"): "free text about a protection",
    ("motif.agent.core.mediation.principal.PrincipalContext", "tenant_id"): (
        "the empty tenant id is the unspecified tenant"
    ),
    ("motif.agent.core.mediation.principal.SignedDelegation", "tenant_id"): (
        "the empty tenant id is the unspecified tenant"
    ),
}
SAMPLE_OVERRIDES = {
    ("motif.agent.app.pack.Pack", "group"): "domain",
    ("motif.agent.bridge.ruleset.Endpoint", "path"): "/x",
    ("motif.agent.sdk.profile.Setting", "name"): "subject.parameter",
}
UNSAMPLED = {
    "motif.agent.ext.integrations.langchain.LangChainModel": "needs a LangChain chat model",
    "motif.agent.ext.integrations.langchain.LangChainTool": "needs a LangChain tool",
    "motif.agent.ext.integrations.langchain.MediatedChatModel": "needs a live run context",
    "motif.agent.ext.integrations.mcp.McpToolset": "needs an MCP session",
    "motif.agent.ext.replay.recording.Recorder": "needs a vault and a recording log",
    "motif.agent.core.digest.Snapshot": "its digest is computed from its content",
    "motif.agent.core.assurance.receipt.ReceiptAuthority": "needs open runs from a runtime",
    "motif.agent.ext.trust.human_review.HumanReviewVerifier": "needs an approval ledger",
    "motif.agent.ext.trust.authoring.ApprovalIssuer": "needs an approval ledger",
    "motif.agent.sdk.security.signing.ReceiptIssuer": "needs an issuance ledger",
    "motif.agent.sdk.security.signing.LabelIssuer": "needs a label authority",
}


class Unsampled(LookupError): ...


def sample_of(hint: Any, depth: int = 0) -> Any:
    if isinstance(hint, typing.TypeAliasType):
        return sample_of(hint.__value__, depth)
    origin = typing.get_origin(hint)
    arguments = typing.get_args(hint)
    if hint is str or hint is Any:
        return FILLED
    if hint is bool:
        return True
    if hint is int:
        return 1
    if hint is bytes:
        return b"x" * 32
    if hint is datetime:
        return SAMPLE_TIME
    if hint is timedelta:
        return timedelta(minutes=5)
    if origin is typing.Literal:
        return arguments[0]
    if origin in {typing.Union, types.UnionType}:
        return None if type(None) in arguments else sample_of(arguments[0], depth)
    if origin is tuple:
        return tuple(sample_of(argument, depth) for argument in arguments if argument is not ...)
    if origin is frozenset:
        return frozenset()
    if origin in {dict, Mapping}:
        return {}
    if origin is Iterable:
        return ("https://example.com",)
    if origin is Callable:
        return lambda *arguments, **options: SAMPLE_TIME
    if hint is Signer:
        return HmacSigner(b"k" * 32)
    if hint is SignatureVerifier:
        return HmacVerifier(b"k" * 32)
    if inspect.isclass(hint) and issubclass(hint, enum.Enum):
        return next(iter(hint))
    if inspect.isclass(hint) and depth < SAMPLE_DEPTH:
        parameters = required_parameters(hint)
        if parameters is not None:
            return hint(**{name: sample_of(kind, depth + 1) for name, kind in parameters.items()})
    raise Unsampled(hint)


def required_parameters(cls: type) -> dict[str, Any] | None:
    """The required parameters of a class's constructor and their type hints."""
    try:
        signature = inspect.signature(cls)
        hints = typing.get_type_hints(vars(cls).get("__init__") or cls)
    except (TypeError, ValueError, NameError):
        return None
    return {
        parameter.name: hints.get(parameter.name, Any)
        for parameter in signature.parameters.values()
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        in {inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY}
    }


def public_classes() -> Iterator[tuple[str, type]]:
    seen: set[type] = set()
    for module_name in sorted(PUBLIC | EXTENSION):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        for name in getattr(module, "__all__", ()):
            cls = getattr(module, name, None)
            if not inspect.isclass(cls) or issubclass(cls, BaseException) or cls in seen:
                continue
            seen.add(cls)
            yield f"{cls.__module__}.{cls.__qualname__}", cls


def text_constructed() -> Iterator[tuple[str, type, str, dict[str, Any]]]:
    for path, cls in public_classes():
        parameters = required_parameters(cls)
        texts = [name for name, hint in (parameters or {}).items() if hint is str]
        if not texts or path in UNSAMPLED:
            continue
        assert parameters is not None
        arguments = {
            name: SAMPLE_OVERRIDES.get((path, name), sample_of(hint))
            for name, hint in parameters.items()
        }
        for parameter in texts:
            if (path, parameter) not in BLANK_ALLOWED:
                yield path, cls, parameter, arguments


CONSTRUCTED = sorted(text_constructed(), key=lambda case: (case[0], case[2]))


def test_the_probe_finds_the_classes_named_by_text() -> None:
    paths = {path for path, *_ in CONSTRUCTED}
    assert "motif.agent.core.mediation.permission_value.Permission" in paths
    assert "motif.agent.core.mediation.principal.PrincipalRef" in paths
    assert "motif.agent.sdk.execution._records.ExecutionRequest" in paths
    assert "motif.agent.core.mediation.kernel.Operation" in paths


def test_every_sampled_class_is_built_from_its_samples() -> None:
    unbuilt = []
    for path, cls, _, arguments in CONSTRUCTED:
        try:
            cls(**arguments)
        except (ValueError, TypeError, SdkError) as error:
            unbuilt.append(f"{path}: {error}")
    assert unbuilt == []


def test_every_unsampled_class_still_exists() -> None:
    paths = {path for path, _ in public_classes()}
    assert set(UNSAMPLED) <= paths


@pytest.mark.parametrize(
    ("path", "cls", "parameter", "arguments"),
    CONSTRUCTED,
    ids=[f"{path}.{parameter}" for path, _, parameter, _ in CONSTRUCTED],
)
@examples(10)
@given(blank=BLANK)
def test_a_public_class_refuses_a_blank_name(
    path: str, cls: Callable[..., Any], parameter: str, arguments: dict[str, Any], blank: str
) -> None:
    with pytest.raises((ValueError, TypeError, SdkError)):
        cls(**{**arguments, parameter: blank})


@examples(20)
@given(resource=st.one_of(BLANK, st.just(FILLED)), action=st.one_of(BLANK, st.just(FILLED)))
def test_register_refuses_a_blank_resource_or_action(resource: str, action: str) -> None:
    if resource == action == FILLED:
        return
    with pytest.raises(SdkError, match="resource and action must be non-empty text"):
        register(resource, action)
