from pathlib import Path
from typing import Annotated, Any

import pytest

pytest.importorskip("fastapi")

import httpx  # noqa: E402
from fastapi import Depends, FastAPI, Request  # noqa: E402

from app_support import MODEL_PERMISSION, TEST_PRINCIPAL, secure_kwargs  # noqa: E402
from motif.agent import App  # noqa: E402
from motif.agent.core.audit import AuditEvent  # noqa: E402
from motif.agent.core.effects.errors import JournalUnavailable  # noqa: E402
from motif.agent.core.mediation.permission_value import Permission  # noqa: E402
from motif.agent.core.mediation.principal import PrincipalContext  # noqa: E402
from motif.agent.ext.integrations.fastapi import install, motif_context  # noqa: E402
from motif.agent.sdk import Context, Runtime  # noqa: E402


def client(api: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://test")


class FailsAfterTheEffect:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def append(self, event: AuditEvent) -> None:
        if self.sent:
            raise OSError("secret disk detail")


def principal_of(request: Request) -> PrincipalContext:
    return TEST_PRINCIPAL


async def test_an_audit_failure_after_the_effect_is_not_answered_as_retryable(
    tmp_path: Path,
) -> None:
    sink = FailsAfterTheEffect()
    kwargs = secure_kwargs(
        tmp_path, permissions=(MODEL_PERMISSION, Permission("documents", "search"))
    )
    kwargs["audit"] = sink
    app = App.secure(**kwargs)

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        sink.sent.append(query)
        return [f"doc:{query}"]

    api = FastAPI()
    install(api, app, principal=principal_of)

    @api.post("/search")
    async def search_route(ctx: Annotated[Context, Depends(motif_context)]) -> Any:
        return await ctx.tool(search, "hi")

    async with client(api) as http:
        response = await http.post("/search")
    body = response.json()
    assert sink.sent == ["hi"]
    assert response.status_code == 502
    assert "retry-after" not in response.headers
    assert body["error"] == "effect_unaudited"
    assert (body["state"], body["certainty"], body["retry_safe"]) == (
        "confirmed",
        "confirmed",
        False,
    )
    assert "documents.search" in body["effect_id"]
    assert "secret disk detail" not in response.text


async def test_a_request_after_the_runtime_closed_gets_503_with_retry_after() -> None:
    runtime = Runtime.development()
    api = FastAPI()
    install(api, runtime)

    @api.get("/run")
    async def run(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, str]:
        return {"run_id": ctx.run_id}

    await runtime.aclose()
    async with client(api) as http:
        response = await http.get("/run")
    assert response.status_code == 503
    assert response.headers["retry-after"]
    assert response.json() == {"error": "runtime_closed", "type": "RuntimeClosed"}


def journal_failure(**facts: Any) -> JournalUnavailable:
    error = JournalUnavailable("secret database detail")
    for name, value in facts.items():
        setattr(error, name, value)
    return error


@pytest.mark.parametrize(
    ("error", "status", "retry_after"),
    [
        (journal_failure(effect_id="fx", certainty="not_executed"), 503, True),
        (journal_failure(effect_id="fx", certainty="unknown"), 502, False),
        (journal_failure(), 502, False),
    ],
)
async def test_journal_unavailable_invites_a_retry_only_when_core_says_it_is_safe(
    error: JournalUnavailable, status: int, retry_after: bool
) -> None:
    api = FastAPI()
    install(api, Runtime.development())

    @api.get("/journal")
    async def journal() -> Any:
        raise error

    async with client(api) as http:
        response = await http.get("/journal")
    assert response.status_code == status
    assert ("retry-after" in response.headers) is retry_after
    assert response.json()["error"] == "journal_unavailable"
    assert "secret" not in response.text
    if error.effect_id is None:
        assert response.json()["certainty"] == "unknown"
    else:
        assert response.json()["certainty"] == error.certainty
        assert response.json()["effect_id"] == "fx"
