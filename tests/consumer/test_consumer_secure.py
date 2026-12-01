"""Consumer contract: a SECURE app built from public imports only runs, isolates tenants and
fails fast when weakened. Only ``motif.agent``, ``motif.agent.app`` and ``motif.agent.sdk`` are
imported here and in ``secure_app.py``."""

import ast
from pathlib import Path
from typing import Any

import pytest

from consumer.secure_app import build_secure_app
from motif.agent.app import PrincipalContext, PrincipalRef, require_secure_posture
from motif.agent.sdk import Context, MediationDenied, ReleaseDecision, ReleaseResult, Verdict

PUBLIC_MODULES = {"motif.agent", "motif.agent.app", "motif.agent.sdk"}


def principal(user: str, tenant: str) -> PrincipalContext:
    return PrincipalContext(
        requester=PrincipalRef("user", user),
        actor=PrincipalRef("agent", "assistant"),
        service=PrincipalRef("service", "api"),
        tenant_id=tenant,
    )


def secure_app(tmp_path: Path) -> Any:
    app = build_secure_app(tmp_path, users=["alice"], required={"answer.safe"})

    async def chat(request: dict[str, Any]) -> dict[str, Any]:
        return {"text": f"hello {request['message']}"}

    app.model("chat-model", chat)

    @app.check("answer.safe")
    def safe(value: Any, evidence: list[Any]) -> Verdict:
        return Verdict.PASS

    @app.agent(requires=["answer.safe"])
    async def ask(ctx: Context, message: str) -> ReleaseResult:
        reply = await ctx.model("chat-model", {"message": message})
        return await ctx.release({"answer": reply["text"]})

    return app, ask


async def test_secure_app_from_public_imports_releases_and_isolates_tenants(
    tmp_path: Path,
) -> None:
    app, ask = secure_app(tmp_path)
    report = require_secure_posture(app)
    assert report.weakened is False
    result = await app.arun(ask, principal=principal("alice", "acme"), message="hi")
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {"answer": "hello hi"}
    with pytest.raises(MediationDenied):
        await app.arun(ask, principal=principal("alice", "other-tenant"), message="hi")
    await app.aclose()


def test_consumer_files_import_only_public_modules() -> None:
    here = Path(__file__).parent
    for path in (here / "secure_app.py", Path(__file__)):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("motif"):
                assert node.module in PUBLIC_MODULES, f"{path.name}: {node.module}"
