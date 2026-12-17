from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app_support import (
    MODEL_PERMISSION,
    TEST_PRINCIPAL,
    Recorded,
    secure_kwargs,
    security_for,
)
from motif.agent import App
from motif.agent.core.digest import Snapshot
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.sdk import (
    MODEL_ACTION,
    Context,
    OperationKind,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    Verdict,
    agent,
    json_adapter,
    register,
    verifier,
)
from motif.agent.sdk.execution.development import declared_registry

RELEASE = ReleaseDecision.RELEASE
CITED = frozenset({"answer.cited"})


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


async def search_documents(query: str) -> list[str]:
    return [f"doc:{query}"] if query != "nothing" else []


def cited(value: Any, evidence: list[Any]) -> bool:
    return bool(evidence)


def cited_plain(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Verdict:
    return Verdict.PASS if evidence else Verdict.FAIL


async def answer(ctx: Context, search: Any, message: str) -> ReleaseResult:
    reply = await ctx.model("chat-model", {"message": message})
    sources = await ctx.tool(search, message)
    return await ctx.release({"answer": reply["text"]}, evidence=sources)


def _agent_body(search: Any) -> Callable[[Context, str], Awaitable[ReleaseResult]]:
    async def chat(ctx: Context, message: str) -> ReleaseResult:
        return await answer(ctx, search, message)

    return chat


async def run_on(runtime: Runtime, entry: Any, message: str) -> ReleaseResult:
    async with runtime.run("equivalence", TEST_PRINCIPAL) as ctx:
        result: ReleaseResult = await entry(ctx, message=message)
    return result


async def test_a_development_app_and_runtime_development_emit_the_same_events() -> None:
    for message in ("hi", "nothing"):
        app_sink, runtime_sink = Recorded(), Recorded()
        app = App.development(audit=app_sink, banner=False, summary=False)
        app.model("chat-model", echo_model)
        search_app = app.tool(name="documents.search", key_scope="run", key="query")(
            search_documents
        )
        app.check("answer.cited")(cited)
        chat_app = app.agent(requires=["answer.cited"])(_agent_body(search_app))

        search_runtime = register("documents", "search", key_scope="run", key="query")(
            search_documents
        )
        chat_runtime = agent(requires=["answer.cited"])(_agent_body(search_runtime))
        runtime = Runtime.development(
            models={"chat-model": echo_model},
            agents=[chat_runtime],
            registered=[search_runtime],
            verifiers=[verifier("answer.cited", mediated=False, verifier_id="cited")(cited_plain)],
            audit=runtime_sink,
            policy_scope="agent",
        )

        left = await app.arun(
            chat_app, run_id="equivalence", principal=TEST_PRINCIPAL, message=message
        )
        right = await run_on(runtime, chat_runtime, message)
        assert left.decision == right.decision
        assert left.decision is (ReleaseDecision.BLOCK if message == "nothing" else RELEASE)
        assert app_sink.sequence() == runtime_sink.sequence()
        assert len(app_sink.sequence()) > 5


async def test_a_secure_app_and_runtime_local_emit_the_same_events(tmp_path: Path) -> None:
    permissions = (MODEL_PERMISSION, Permission("documents", "search"))
    for message in ("hi", "nothing"):
        app_sink, runtime_sink = Recorded(), Recorded()
        arguments = secure_kwargs(tmp_path, required=CITED, permissions=permissions, sink=app_sink)
        app = App.secure(**arguments)
        app.model("chat-model", echo_model)
        search_app = app.tool(name="documents.search", key_scope="run", key="query")(
            search_documents
        )
        app.check("answer.cited")(cited)
        chat_app = app.agent(requires=["answer.cited"])(_agent_body(search_app))

        other = secure_kwargs(tmp_path, required=CITED, permissions=permissions, sink=runtime_sink)
        search_runtime = register("documents", "search", key_scope="run", key="query")(
            search_documents
        )
        chat_runtime = agent(requires=["answer.cited"])(_agent_body(search_runtime))
        checks = [verifier("answer.cited", mediated=False, verifier_id="cited")(cited_plain)]
        runtime = Runtime.local(
            registry=declared_registry([chat_runtime], checks),
            verifiers=checks,
            security=security_for(other),
            adapters={
                (OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION): json_adapter(echo_model)
            },
            journal=other["journal"],
            audit=runtime_sink,
            agents=[chat_runtime],
            registered=[search_runtime],
            policy_scope="union",
        )

        left = await app.arun(
            chat_app, run_id="equivalence", principal=TEST_PRINCIPAL, message=message
        )
        right = await run_on(runtime, chat_runtime, message)
        assert left.decision == right.decision
        assert left.decision is (ReleaseDecision.BLOCK if message == "nothing" else RELEASE)
        assert app_sink.sequence() == runtime_sink.sequence()
