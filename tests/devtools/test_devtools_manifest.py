from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from devtools_support import CHAT_APP, ModuleWriter, module_writer
from tystio.agent.devtools.app import AgentApp, AppLoadError, agent_spec
from tystio.agent.devtools.manifest import build_manifest
from tystio.agent.sdk import NodeKind
from tystio.agent.sdk.execution.services import RuntimeServices
from tystio.agent.sdk.security.release_basis import ReleaseBasis
from tystio.viewer.analysis import display_path
from tystio.viewer.schema import ManifestError, validate_manifest

MOMENT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    yield from module_writer(tmp_path, monkeypatch)


def manifest_of(app: AgentApp) -> dict[str, Any]:
    manifest = build_manifest(app, generated_at=MOMENT)
    validate_manifest(manifest)
    return manifest


def diagnostics(manifest: dict[str, Any], code: str) -> list[dict[str, Any]]:
    return [d for d in manifest["diagnostics"] if d["code"] == code]


def codes(manifest: dict[str, Any]) -> set[str]:
    return {d["code"] for d in manifest["diagnostics"]}


HEADER = """
from typing import Any

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import (
    MODEL_ACTION,
    Context,
    OperationKind,
    ReleaseResult,
    Runtime,
    Verdict,
    agent,
    block,
    register,
    verifier,
)


async def echo(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": "x"}
"""


@pytest.fixture
def chat(modules: ModuleWriter) -> ModuleType:
    return modules.load(CHAT_APP, "chat")


def test_the_manifest_describes_agents_nodes_slots_and_policy(chat: ModuleType) -> None:
    name = chat.__name__
    manifest = manifest_of(chat.build())
    assert manifest["schema_version"] == "1"
    assert manifest["generated_at"] == "2026-01-02T03:04:05+00:00"
    assert manifest["version"] == "v1"
    assert manifest["agents"] == [
        {
            "id": "chat",
            "node_id": f"{name}.chat",
            "entrypoint": f"{name}:chat",
            "requires": [],
            "inputs": [{"name": "message", "annotation": "str", "default": None}],
        },
        {
            "id": "explode",
            "node_id": f"{name}.explode",
            "entrypoint": f"{name}:explode",
            "requires": [],
            "inputs": [],
        },
        {
            "id": "plain",
            "node_id": f"{name}.plain",
            "entrypoint": f"{name}:plain",
            "requires": [],
            "inputs": [{"name": "n", "annotation": "int", "default": None}],
        },
    ]
    nodes = {node["id"]: node for node in manifest["nodes"]}
    assert sorted(nodes) == [f"{name}.chat", f"{name}.draft", f"{name}.explode", f"{name}.plain"]
    draft = nodes[f"{name}.draft"]
    assert draft["kind"] == "block"
    assert draft["role"] == "draft a reply"
    assert draft["location"]["file"].endswith(f"{name}.py")
    assert draft["interface"]["text"] == "(ctx: Context, message: str) -> dict[str, Any]"
    assert nodes[f"{name}.chat"]["description"] == "greets the caller"
    assert manifest["slots"] == [
        {
            "id": "model_call:chat-model.complete",
            "kind": "model",
            "target": "model_call:chat-model.complete",
            "active": [
                {
                    "implementation": (
                        "tystio.agent.sdk.execution.adapters.json_adapter.<locals>.adapter"
                    ),
                    "version": None,
                }
            ],
            "candidates": [],
        }
    ]
    assert manifest["edges"] == [
        {
            "from": f"{name}.chat",
            "to": f"{name}.draft",
            "certainty": "confirmed",
            "kinds": [],
        },
        {
            "from": f"{name}.draft",
            "to": "model_call:chat-model.complete",
            "certainty": "confirmed",
            "kinds": [],
        },
    ]
    assert manifest["policy"] == {
        "required_dimensions": [],
        "layers": [{"name": "development", "source": "static"}],
        "policy_version": None,
    }
    assert manifest["catalog"] == []
    assert manifest["diagnostics"] == []


def test_generated_at_defaults_to_now_in_utc(chat: ModuleType) -> None:
    before = datetime.now(UTC).replace(microsecond=0)
    stamp = datetime.fromisoformat(build_manifest(chat.build())["generated_at"])
    assert before <= stamp <= datetime.now(UTC)
    assert stamp.microsecond == 0


def test_agent_layers_are_marked_as_coming_from_agents(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@verifier("demo.tone")
def polite(subject: Any, evidence: Any) -> Verdict:
    return Verdict.PASS


@agent(requires=["demo.tone"])
async def strict(ctx: Context) -> ReleaseResult:
    return await ctx.release({})


def build() -> AgentApp:
    runtime = Runtime.development(agents=[strict], verifiers=[polite])
    return AgentApp(runtime=runtime, agents=[strict])
"""
    )
    manifest = manifest_of(module.build())
    assert manifest["policy"]["required_dimensions"] == ["demo.tone"]
    assert manifest["policy"]["layers"] == [
        {"name": "development", "source": "static"},
        {"name": f"agent:{module.__name__}.strict", "source": "agent"},
    ]
    assert manifest["agents"][0]["requires"] == ["demo.tone"]
    [slot] = manifest["slots"]
    assert slot["id"] == "verifier:demo.tone"
    assert slot["active"][0]["version"] == "1"
    assert codes(manifest) == set()


def test_an_app_check_is_located_in_the_file_that_defines_it(modules: ModuleWriter) -> None:
    module = modules.load(
        """
from typing import Any

from tystio.agent.app import App
from tystio.agent.sdk import Context, ReleaseResult

app = App.development(audit=None, banner=False, summary=False, trace=False)


@app.check("answer.present")
def answer_present(candidate: Any, evidence: list[Any]) -> bool:
    return bool(candidate)


@app.agent(requires=["answer.present"])
async def reply(ctx: Context) -> ReleaseResult:
    return await ctx.release({"answer": "x"})


def build() -> Any:
    return app.agent_app()
"""
    )
    manifest = manifest_of(module.build())
    nodes = {node["id"]: node for node in manifest["nodes"]}
    location = nodes[f"{module.__name__}.answer_present"]["location"]
    assert location["file"].endswith(f"{module.__name__}.py")
    assert location["line"] == 9


def test_the_catalog_marks_blocks_used_by_the_agents(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@block
async def used(ctx: Context) -> dict[str, Any]:
    return {}


@block(description="a spare block")
async def spare(ctx: Context) -> dict[str, Any]:
    return {}


@agent
async def worker(ctx: Context) -> dict[str, Any]:
    return await used(ctx)


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[worker], catalog=[used, spare])
"""
    )
    catalog = manifest_of(module.build())["catalog"]
    assert [(entry["name"], entry["used"]) for entry in catalog] == [
        ("spare", False),
        ("used", True),
    ]
    assert catalog[0]["description"] == "a spare block"


def test_a_catalog_entry_must_be_a_block(chat: ModuleType) -> None:
    app = chat.build()
    broken = AgentApp(runtime=app.runtime, agents=app.agents, catalog=[chat.chat])
    with pytest.raises(ManifestError, match="catalog: .* is not a @block"):
        build_manifest(broken)


def test_an_undecorated_agent_function_is_described_from_its_source(
    modules: ModuleWriter,
) -> None:
    module = modules.load(
        HEADER
        + """
async def bare(ctx: Context, text: str) -> str:
    return text


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[bare])
"""
    )
    spec = agent_spec(module.bare)
    assert spec.kind is NodeKind.AGENT
    assert (spec.node_id, spec.name) == (f"{module.__name__}.bare", "bare")
    assert spec.location is not None
    manifest = manifest_of(module.build())
    assert manifest["agents"][0]["entrypoint"] == f"{module.__name__}:bare"
    assert manifest["nodes"][0]["interface"]["text"] == "(ctx: Context, text: str) -> str"


def test_a_block_cannot_be_listed_as_an_agent(chat: ModuleType) -> None:
    with pytest.raises(AppLoadError, match=r"^devtools/app.py: agents: .* is a block node, not"):
        agent_spec(chat.draft)


def test_agent_names_must_be_unique(chat: ModuleType) -> None:
    app = chat.build()
    twice = AgentApp(runtime=app.runtime, agents=[chat.chat, chat.chat])
    with pytest.raises(ManifestError, match=r"^devtools/app.py: agents: duplicate agent name chat"):
        build_manifest(twice)


def test_candidates_are_checked_against_their_slot(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
class Polite:
    verifier_id = "polite"
    verifier_version = "1"
    dimension_id = "demo.tone"

    async def verify(self, calls: Any, subject: Any, evidence: Any) -> Verdict:
        return Verdict.PASS


class Kinder(Polite):
    verifier_id = "kinder"
    verifier_version = "2"


async def better_model(content: bytes, operation: Any) -> bytes:
    return content


def broken_model(content: bytes, operation: Any) -> bytes:
    return content


@agent
async def chat(ctx: Context) -> dict[str, Any]:
    return await ctx.invoke(OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {})


def build() -> AgentApp:
    runtime = Runtime.development(
        models={"chat-model": echo}, verifiers=[Polite()], require=["demo.tone"]
    )
    return AgentApp(
        runtime=runtime,
        agents=[chat],
        candidates={
            "model_call:chat-model.complete": [better_model, broken_model],
            "verifier:demo.tone": [Kinder()],
        },
    )
"""
    )
    slots = {slot["id"]: slot for slot in manifest_of(module.build())["slots"]}
    model = slots["model_call:chat-model.complete"]["candidates"]
    assert [(c["implementation"], c["compatible"]) for c in model] == [
        (f"{module.__name__}.better_model", True),
        (f"{module.__name__}.broken_model", False),
    ]
    assert (
        model[0]["snippet"] == 'adapters={("model_call", "chat-model", "complete"): better_model}'
    )
    assert model[1]["snippet"] is None
    assert model[1]["diagnostics"][0].startswith("The call is not a coroutine.")
    verifier_slot = slots["verifier:demo.tone"]
    assert verifier_slot["active"] == [
        {"implementation": f"{module.__name__}.Polite", "version": "1"}
    ]
    [kinder] = verifier_slot["candidates"]
    assert kinder["version"] == "2"
    assert kinder["compatible"] is True
    assert kinder["snippet"] == "verifiers=[Kinder()]"


def test_an_unregistered_route_is_an_error_at_each_caller(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@agent
async def chat(ctx: Context) -> dict[str, Any]:
    return await ctx.invoke(OperationKind.MODEL_CALL, "ghost-model", MODEL_ACTION, {})


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[chat])
"""
    )
    manifest = manifest_of(module.build())
    assert diagnostics(manifest, "route_unregistered") == [
        {
            "level": "error",
            "code": "route_unregistered",
            "message": "The route model_call:ghost-model.complete is not registered with the "
            "runtime, so it is refused at run time.",
            "node_id": f"{module.__name__}.chat",
        }
    ]
    [slot] = manifest["slots"]
    assert (slot["id"], slot["active"]) == ("model_call:ghost-model.complete", [])


def test_a_registered_route_that_no_code_uses_is_reported(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@agent
async def quiet(ctx: Context) -> dict[str, Any]:
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(models={"spare-model": echo}), agents=[quiet])
"""
    )
    assert diagnostics(manifest_of(module.build()), "route_unreferenced") == [
        {
            "level": "info",
            "code": "route_unreferenced",
            "message": "The route model_call:spare-model.complete is registered but the analysed "
            "code does not use it. Dynamic calls and routes built from non-literal arguments "
            "are not analysed.",
            "node_id": "model_call:spare-model.complete",
        }
    ]


SCOPED = """
WIDE = (OperationKind.MODEL_CALL, "wide-model", MODEL_ACTION)
NARROW = (OperationKind.MODEL_CALL, "narrow-model", MODEL_ACTION)


@block(calls=[NARROW, WIDE])
async def broad(ctx: Context) -> dict[str, Any]:
    return await ctx.invoke(OperationKind.MODEL_CALL, "wide-model", MODEL_ACTION, {})


@block
async def unscoped(ctx: Context) -> dict[str, Any]:
    return await ctx.invoke(OperationKind.MODEL_CALL, "wide-model", MODEL_ACTION, {})


@agent(calls=[NARROW])
async def careful(ctx: Context) -> dict[str, Any]:
    await broad(ctx)
    await unscoped(ctx)
    return await ctx.invoke(OperationKind.MODEL_CALL, "narrow-model", MODEL_ACTION, {})


def build() -> AgentApp:
    models = {"wide-model": echo, "narrow-model": echo}
    return AgentApp(runtime=Runtime.development(models=models), agents=[careful])
"""


def test_an_inner_scope_beyond_the_outer_scope_is_a_conflict(modules: ModuleWriter) -> None:
    module = modules.load(HEADER + SCOPED)
    name = module.__name__
    manifest = manifest_of(module.build())
    assert diagnostics(manifest, "scope_conflict") == [
        {
            "level": "warning",
            "code": "scope_conflict",
            "message": "model_call:wide-model.complete in the call scope of broad is outside the "
            "scope of careful, so it cannot be used when run through careful.",
            "node_id": f"{name}.broad",
        }
    ]
    nodes = {node["name"]: node for node in manifest["nodes"]}
    assert nodes["careful"]["calls"] == ["model_call:narrow-model.complete"]
    assert nodes["broad"]["calls"] == [
        "model_call:narrow-model.complete",
        "model_call:wide-model.complete",
    ]
    assert nodes["unscoped"]["calls"] is None


def test_a_reachable_call_outside_the_scope_is_refused_with_node_scope(
    modules: ModuleWriter,
) -> None:
    module = modules.load(HEADER + SCOPED)
    name = module.__name__
    found = diagnostics(manifest_of(module.build()), "call_outside_scope")
    assert [d["node_id"] for d in found] == [f"{name}.broad", f"{name}.unscoped"]
    assert found[0]["message"] == (
        "The route model_call:wide-model.complete is outside the call scope (calls) of careful, "
        "so it is refused at run time with node_scope."
    )
    assert {d["level"] for d in found} == {"warning"}


def test_an_sdk_client_without_http_client_bypasses_mediation(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
class Anthropic:
    def __init__(self, **options: Any) -> None:
        self.options = options


class sdk:
    OpenAI = Anthropic


@agent
async def direct(ctx: Context) -> dict[str, Any]:
    Anthropic()
    sdk.OpenAI(api_key="k")
    Anthropic(http_client=object())
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[direct])
"""
    )
    found = diagnostics(manifest_of(module.build()), "unmediated_client")
    assert sorted(d["message"].split("(...)")[0] for d in found) == [
        "Anthropic",
        "Anthropic",
        "OpenAI",
    ]
    first = found[0]
    file = str(module.__file__)
    source = Path(file).read_text(encoding="utf-8").splitlines()
    line = next(n for n, text in enumerate(source, 1) if text.strip() == "Anthropic()")
    assert first["message"] == (
        "Anthropic(...) is created without a mediated http_client, so SDK requests bypass "
        f"mediation ({display_path(file)}:{line}). Make the client with anthropic_client(ctx), "
        "or pass http_client=http.client(ctx, provider)."
    )
    assert first["level"] == "warning"
    assert first["node_id"] == f"{module.__name__}.direct"


def test_only_an_http_client_from_a_mediated_factory_counts_as_mediated(
    modules: ModuleWriter,
) -> None:
    module = modules.load(
        HEADER
        + """
class Anthropic:
    def __init__(self, **options: Any) -> None:
        self.options = options


class httpx:
    AsyncClient = Anthropic


class http:
    @staticmethod
    def client(ctx: Context, provider: str) -> Any:
        return httpx.AsyncClient()


client = http.client


@agent
async def plain(ctx: Context) -> dict[str, Any]:
    Anthropic(http_client=httpx.AsyncClient())
    return {}


@agent
async def held(ctx: Context) -> dict[str, Any]:
    handle = http.client(ctx, "anthropic")
    Anthropic(http_client=handle)
    return {}


@agent
async def mediated(ctx: Context) -> dict[str, Any]:
    Anthropic(http_client=http.client(ctx, "anthropic"))
    Anthropic(http_client=client(ctx, "anthropic"), api_key="k")
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[plain, held, mediated])
"""
    )
    found = diagnostics(manifest_of(module.build()), "unmediated_client")
    name = module.__name__
    assert sorted(d["node_id"] for d in found) == [f"{name}.held", f"{name}.plain"]
    assert all("anthropic_client(ctx)" in d["message"] for d in found)


def test_sdk_clients_without_http_client_name_their_mediating_helper(
    modules: ModuleWriter,
) -> None:
    module = modules.load(
        HEADER
        + """
class Made:
    def __init__(self, *args: Any, **options: Any) -> None:
        self.options = options


class genai:
    Client = Made


class ollama:
    AsyncClient = Made


class httpx:
    AsyncClient = Made


Mistral = AsyncClientV2 = AsyncAzureOpenAI = OpenAIProvider = Client = Made


@agent
async def direct(ctx: Context) -> dict[str, Any]:
    genai.Client(api_key="k")
    Mistral(api_key="k")
    AsyncClientV2()
    ollama.AsyncClient(host="h")
    AsyncAzureOpenAI(api_key="k")
    OpenAIProvider(api_key="k")
    httpx.AsyncClient()
    Client()
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[direct])
"""
    )
    found = diagnostics(manifest_of(module.build()), "unmediated_client")
    messages = {d["message"].split("(...)")[0]: d["message"] for d in found}
    assert sorted(messages) == [
        "AsyncAzureOpenAI",
        "AsyncClientV2",
        "Mistral",
        "OpenAIProvider",
        "genai.Client",
        "ollama.AsyncClient",
    ]
    assert messages["genai.Client"].endswith(
        "Make the client with gemini_client(ctx) from tystio.agent.bridge.gemini."
    )
    assert "mistral_client(ctx)" in messages["Mistral"]
    assert "cohere_client(ctx)" in messages["AsyncClientV2"]
    assert "ollama_client(ctx)" in messages["ollama.AsyncClient"]
    assert "http_client=http.client(ctx, provider)" in messages["OpenAIProvider"]


def test_imported_sdk_clients_are_followed_through_their_import(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
import google.genai
import google.genai as gg
from cohere import Client as CohereClient
from ollama import AsyncClient
from openai import AzureOpenAI


@agent
async def imported(ctx: Context) -> dict[str, Any]:
    if ctx is None:
        AsyncClient(host="h")
        google.genai.Client(api_key="k")
        gg.Client(api_key="k")
        CohereClient(api_key="k")
        AzureOpenAI(api_key="k")
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[imported])
"""
    )
    found = diagnostics(manifest_of(module.build()), "unmediated_client")
    messages = sorted(d["message"].split("(...)")[0] for d in found)
    assert messages == [
        "AzureOpenAI",
        "cohere.Client",
        "genai.Client",
        "genai.Client",
        "ollama.AsyncClient",
    ]
    azure = next(d["message"] for d in found if d["message"].startswith("AzureOpenAI"))
    assert "anthropic_client" not in azure and azure.endswith(
        "Pass http_client=http.client(ctx, provider)."
    )


def test_a_granted_dimension_without_a_verifier_is_an_error(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@block(grants=["demo.tone"])
async def draft(ctx: Context) -> dict[str, Any]:
    return {}


@agent
async def chat(ctx: Context) -> dict[str, Any]:
    await ctx.verify("demo.facts", {})
    return await draft(ctx)


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[chat])
"""
    )
    name = module.__name__
    manifest = manifest_of(module.build())
    found = diagnostics(manifest, "verifier_missing")
    assert [(d["level"], d["message"], d["node_id"]) for d in found] == [
        ("error", "No verifier is registered for the dimension demo.facts.", f"{name}.chat"),
        ("error", "No verifier is registered for the dimension demo.tone.", f"{name}.draft"),
    ]
    assert {slot["id"] for slot in manifest["slots"]} == {
        "verifier:demo.facts",
        "verifier:demo.tone",
    }
    assert {
        "from": f"{name}.draft",
        "to": "verifier:demo.tone",
        "certainty": "confirmed",
        "kinds": [],
    } in (manifest["edges"])


def test_a_policy_dimension_without_a_verifier_withholds_releases(
    modules: ModuleWriter,
) -> None:
    module = modules.load(
        HEADER
        + """
@agent(requires=["demo.tone"])
async def strict(ctx: Context) -> ReleaseResult:
    return await ctx.release({})


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(agents=[strict]), agents=[strict])
"""
    )
    manifest = manifest_of(module.build())
    assert diagnostics(manifest, "required_dimension_without_verifier") == [
        {
            "level": "error",
            "code": "required_dimension_without_verifier",
            "message": "The policy requires the dimension demo.tone but no verifier is "
            "registered, so releases are withheld.",
            "node_id": "verifier:demo.tone",
        }
    ]
    assert [slot["id"] for slot in manifest["slots"]] == ["verifier:demo.tone"]


@pytest.mark.parametrize(
    ("basis", "detail"),
    [
        (ReleaseBasis(None, None), "no policy"),
        (ReleaseBasis(None, "no_policy_bundle"), "no_policy_bundle"),
    ],
)
def test_a_missing_release_policy_is_an_error(
    chat: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    basis: ReleaseBasis,
    detail: str,
) -> None:
    monkeypatch.setattr(RuntimeServices, "release_basis", lambda self: basis)
    manifest = manifest_of(chat.build())
    assert manifest["policy"]["required_dimensions"] == []
    assert diagnostics(manifest, "release_policy_unavailable") == [
        {
            "level": "error",
            "code": "release_policy_unavailable",
            "message": f"No release policy is available, so every release is withheld ({detail}).",
            "node_id": None,
        }
    ]


def test_a_candidate_for_an_unknown_slot_is_an_error(chat: ModuleType) -> None:
    app = chat.build()
    named = AgentApp(
        runtime=app.runtime,
        agents=app.agents,
        candidates={"verifier:demo.nothing": [object()], "model_call:none.x": []},
    )
    found = diagnostics(manifest_of(named), "candidate_slot_unknown")
    assert [d["message"] for d in found] == [
        "The slot model_call:none.x that the candidate names is not in the manifest.",
        "The slot verifier:demo.nothing that the candidate names is not in the manifest.",
    ]
    assert {d["level"] for d in found} == {"error"}


def test_diagnostics_are_ordered_errors_first(modules: ModuleWriter) -> None:
    module = modules.load(
        HEADER
        + """
@agent
async def chat(ctx: Context, flag: bool) -> dict[str, Any]:
    if flag:
        await ctx.invoke(OperationKind.MODEL_CALL, "ghost-model", MODEL_ACTION, {})
    return {}


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(models={"spare-model": echo}), agents=[chat])
"""
    )
    manifest = manifest_of(module.build())
    assert [d["level"] for d in manifest["diagnostics"]] == ["error", "info"]
    assert [e["certainty"] for e in manifest["edges"]] == ["possible"]


INPUTS_APP = """
from typing import Any

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import Context, Runtime, agent


@agent
async def shaped(
    ctx: Context, question: str, /, limit: int = 3, *notes: str, tone: str = "calm", **extra: Any
) -> None:
    return None


@agent
async def keyword_context(*, ctx: Context, question: str) -> None:
    return None


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[shaped, keyword_context])
"""


def test_agent_inputs_leave_out_the_context_and_arguments_a_run_cannot_name(
    modules: ModuleWriter,
) -> None:
    app = modules.load(INPUTS_APP, "inputs").build()
    inputs = {agent["id"]: agent["inputs"] for agent in manifest_of(app)["agents"]}
    assert inputs["shaped"] == [
        {"name": "limit", "annotation": "int", "default": "3"},
        {"name": "tone", "annotation": "str", "default": "'calm'"},
    ]
    assert inputs["keyword_context"] == [
        {"name": "ctx", "annotation": "Context", "default": None},
        {"name": "question", "annotation": "str", "default": None},
    ]


def test_agent_inputs_are_null_when_the_source_cannot_be_read(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = modules.load(CHAT_APP, "chat").build()
    monkeypatch.setattr("tystio.agent.devtools.manifest.interface_of", lambda value: None)
    assert {agent["inputs"] for agent in manifest_of(app)["agents"]} == {None}
