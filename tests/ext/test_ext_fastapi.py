import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Any

import pytest

pytest.importorskip("fastapi")

import httpx  # noqa: E402
from fastapi import Depends, FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402

from motif.agent.core.assurance.release import DEFAULT_STATUS_MAP  # noqa: E402
from motif.agent.ext.integrations.fastapi import (  # noqa: E402
    install,
    motif_context,
    release_response,
)
from motif.agent.sdk import (  # noqa: E402
    Diagnostic,
    PolicyLayer,
    ReleaseDecision,
    ReleaseResult,
    Runtime,
    SecurityConfig,
    Snapshot,
    Verdict,
    VerificationResult,
    register,
    verifier,
)
from motif.agent.sdk.errors import (  # noqa: E402
    EffectIdConflict,
    RunCapacityExceeded,
    RunIdActive,
    SdkError,
)
from motif.agent.sdk.execution.context import Context  # noqa: E402
from motif.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry  # noqa: E402
from motif.agent.sdk.execution.limits import RuntimeLimits  # noqa: E402

SECRET = "TOP-SECRET-VALUE"


@register("time", "clock")
async def clock() -> str:
    return "noon"


@register("weather", "forecast", key="city", key_scope="global")
async def weather(city: str) -> str:
    return city


@verifier("answer.ok", verifier_id="no-secret")
def no_secret(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if SECRET in subject.content.decode():
        return VerificationResult(Verdict.FAIL, (Diagnostic("leak"),))
    return VerificationResult(Verdict.PASS)


def make_runtime(**kwargs: Any) -> Runtime:
    return Runtime.development(verifiers=[no_secret], require=["answer.ok"], **kwargs)


def make_app(runtime: Runtime, **kwargs: Any) -> FastAPI:
    api = FastAPI()
    install(api, runtime, **kwargs)

    @api.post("/answer")
    async def answer(
        payload: dict[str, Any], ctx: Annotated[Context, Depends(motif_context)]
    ) -> Any:
        return release_response(await ctx.release(payload))

    @api.get("/run-id")
    async def run_id(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, str]:
        return {"run_id": ctx.run_id}

    @api.get("/stream")
    async def stream(ctx: Annotated[Context, Depends(motif_context)]) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            for index in range(5):
                await asyncio.sleep(0)
                result = await ctx.release({"answer": str(index)})
                yield f"{result.decision.value}\n".encode()

        return StreamingResponse(body())

    return api


def client(api: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://test")


async def test_a_released_answer_returns_200_with_the_value() -> None:
    async with client(make_app(make_runtime())) as http:
        response = await http.post("/answer", json={"answer": "ok"})
    assert response.status_code == 200
    assert response.json() == {"decision": "release", "reason": "ok", "value": {"answer": "ok"}}


async def test_a_blocked_answer_returns_422_without_the_blocked_value() -> None:
    async with client(make_app(make_runtime())) as http:
        response = await http.post("/answer", json={"answer": SECRET})
    assert response.status_code == 422
    assert response.json()["decision"] == "block"
    assert SECRET not in response.text
    assert "value" not in response.json()


async def test_a_human_review_answer_returns_202() -> None:
    runtime = Runtime.development(verifiers=[no_secret], require=["answer.ok"], revisable=[])
    api = make_app(runtime)

    @api.get("/review")
    async def review() -> Any:
        return release_response(ReleaseResult(ReleaseDecision.HUMAN_REVIEW, None, "human_review:x"))

    async with client(api) as http:
        response = await http.get("/review")
    assert response.status_code == 202
    assert response.json() == {"decision": "human_review", "reason": "human_review:x"}


async def test_an_unregistered_call_returns_403_with_the_reason_only() -> None:
    runtime = Runtime.development(registered=[clock])
    api = FastAPI()
    install(api, runtime)

    @api.get("/call")
    async def call(ctx: Annotated[Context, Depends(motif_context)]) -> Any:
        return await ctx.tool(weather, SECRET)

    async with client(api) as http:
        response = await http.get("/call")
    assert response.status_code == 403, response.text
    assert "denied" in response.json()
    assert SECRET not in response.text


async def test_the_run_stays_open_for_the_whole_streaming_response() -> None:
    async with client(make_app(make_runtime())) as http:
        response = await http.get("/stream")
    assert response.status_code == 200
    assert response.text.split() == ["release"] * 5


async def test_a_hundred_concurrent_requests_each_get_their_own_run() -> None:
    async with client(make_app(make_runtime())) as http:
        responses = await asyncio.gather(
            *(http.post("/answer", json={"answer": str(i)}) for i in range(100))
        )
    assert {r.status_code for r in responses} == {200}


async def test_a_client_request_id_is_never_the_run_id_and_duplicates_do_not_collide() -> None:
    async with client(make_app(make_runtime())) as http:
        responses = await asyncio.gather(
            *(http.get("/run-id", headers={"x-request-id": "same"}) for _ in range(20))
        )
    ids = [r.json()["run_id"] for r in responses]
    assert {r.status_code for r in responses} == {200}
    assert len(set(ids)) == 20
    assert "same" not in ids


async def test_exhausting_the_run_capacity_returns_503_with_retry_after() -> None:
    small = Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        limits=RuntimeLimits(max_open_runs=1),
    )
    api = FastAPI()
    install(api, small)
    gate = asyncio.Event()
    entered = asyncio.Event()

    @api.get("/hold")
    async def hold(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, bool]:
        entered.set()
        await gate.wait()
        return {"ok": True}

    async with client(api) as http:
        first = asyncio.create_task(http.get("/hold"))
        await entered.wait()
        second = await http.get("/hold")
        gate.set()
        assert (await first).status_code == 200
    assert second.status_code == 503
    assert second.headers["retry-after"]
    assert second.json()["error"] == "run_capacity_exceeded"


async def test_the_users_lifespan_is_composed_and_the_runtime_is_on_the_state() -> None:
    events: list[str] = []

    @asynccontextmanager
    async def user_lifespan(app: FastAPI) -> AsyncIterator[None]:
        events.append("start")
        yield
        events.append("stop")

    runtime = make_runtime()
    api = FastAPI(lifespan=user_lifespan)
    install(api, runtime)
    async with api.router.lifespan_context(api):
        assert api.state.motif_runtime is runtime
        events.append("serving")
    assert events == ["start", "serving", "stop"]


class Sink:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[str] = []
        self.fail = fail

    def flush(self) -> None:
        self.calls.append("flush")
        if self.fail:
            raise OSError("disk")

    def close(self) -> None:
        self.calls.append("close")


async def test_shutdown_flushes_and_closes_the_audit_sink() -> None:
    sink = Sink()
    api = FastAPI()
    install(api, make_runtime(), audit_sink=sink)
    async with api.router.lifespan_context(api):
        pass
    assert sink.calls == ["flush", "close"]


async def test_a_failing_sink_is_logged_and_does_not_break_shutdown(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = Sink(fail=True)
    api = FastAPI()
    install(api, make_runtime(), audit_sink=sink)
    with caplog.at_level(logging.WARNING):
        async with api.router.lifespan_context(api):
            pass
    assert "flush failed" in caplog.text
    assert sink.calls == ["flush", "close"]


async def test_remaining_suspended_runs_are_warned_about_at_shutdown(
    caplog: pytest.LogCaptureFixture,
) -> None:
    runtime = make_runtime()
    runtime.suspended_runs = lambda: ("a", "b")  # type: ignore[method-assign]
    api = FastAPI()
    install(api, runtime)
    with caplog.at_level(logging.WARNING):
        async with api.router.lifespan_context(api):
            pass
    assert "2 suspended runs" in caplog.text


class Holder:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime


async def test_a_target_with_a_runtime_attribute_is_accepted() -> None:
    api = make_app(Holder(make_runtime()))  # type: ignore[arg-type]
    async with client(api) as http:
        assert (await http.post("/answer", json={"answer": "x"})).status_code == 200


def test_a_target_without_a_runtime_is_refused() -> None:
    with pytest.raises(TypeError, match="ext/integrations/fastapi.py: target"):
        install(FastAPI(), object())


async def test_the_principal_factory_runs_per_request() -> None:
    seen: list[str] = []
    from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL

    def factory(request: Request) -> Any:
        seen.append(request.headers["x-user"])
        return DEFAULT_PRINCIPAL

    api = make_app(make_runtime(), principal=factory)
    async with client(api) as http:
        await http.get("/run-id", headers={"x-user": "u1"})
        await http.get("/run-id", headers={"x-user": "u2"})
    assert seen == ["u1", "u2"]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (RunIdActive("secret detail"), 409, "run_id_active"),
        (EffectIdConflict("secret detail"), 409, "effect_id_conflict"),
        (RunCapacityExceeded("secret detail"), 503, "run_capacity_exceeded"),
        (SdkError("secret detail"), 500, "sdk_error"),
    ],
)
async def test_error_handlers_map_status_and_hide_the_message(
    error: Exception, status: int, code: str
) -> None:
    api = make_app(make_runtime())

    @api.get("/boom")
    async def boom() -> Any:
        raise error

    async with client(api) as http:
        response = await http.get("/boom")
    assert response.status_code == status
    assert response.json()["error"] == code
    assert "secret detail" not in response.text
    if status == 503:
        assert "retry-after" in response.headers


def raiser_of(error: Exception) -> Callable[[], Any]:
    def raiser() -> Any:
        raise error

    return raiser


async def test_audit_failure_run_not_active_and_unconfirmed_outcomes() -> None:
    from motif.agent.core.effects.state import EffectState
    from motif.agent.sdk.audit.emitter import AuditWriteFailed
    from motif.agent.sdk.errors import ToolOutcomeUnconfirmed
    from motif.agent.sdk.execution.lifecycle import RunNotActive

    api = make_app(make_runtime())
    errors: dict[str, Exception] = {
        "audit": AuditWriteFailed("secret detail"),
        "closed": RunNotActive("secret detail"),
        "unconfirmed": ToolOutcomeUnconfirmed("fx-1", EffectState.UNKNOWN, module="test"),
    }

    for name, error in errors.items():
        api.add_api_route(f"/{name}", raiser_of(error))
    async with client(api) as http:
        audit = await http.get("/audit")
        closed = await http.get("/closed")
        unconfirmed = await http.get("/unconfirmed")
    assert (audit.status_code, audit.json()["error"]) == (503, "audit_unavailable")
    assert (closed.status_code, closed.json()["error"]) == (500, "run_not_active")
    assert (unconfirmed.status_code, unconfirmed.json()["error"]) == (
        502,
        "tool_outcome_unconfirmed",
    )
    assert unconfirmed.json() == {
        "error": "tool_outcome_unconfirmed",
        "type": "ToolOutcomeUnconfirmed",
        "effect_id": "fx-1",
        "state": "unknown",
        "certainty": "unknown",
        "retry_safe": False,
    }
    assert "secret detail" not in audit.text + closed.text + unconfirmed.text


def test_to_response_maps_every_decision() -> None:
    released = ReleaseResult(ReleaseDecision.RELEASE, b'{"a":1}', "ok")
    assert released.to_response() == (
        200,
        {"decision": "release", "reason": "ok", "value": {"a": 1}},
    )
    for decision in (ReleaseDecision.REVISE, ReleaseDecision.BLOCK, ReleaseDecision.ABSTAIN):
        status, body = ReleaseResult(
            decision, None, "r", (Diagnostic("c1", "t", "d"),)
        ).to_response()
        assert status == 422
        assert body == {"decision": decision.value, "reason": "r", "diagnostics": ["c1"]}
    review = ReleaseResult(ReleaseDecision.HUMAN_REVIEW, None, "r").to_response()
    assert review == (202, {"decision": "human_review", "reason": "r"})


def test_the_status_map_can_be_overridden_without_mutating_the_default() -> None:
    blocked = ReleaseResult(ReleaseDecision.BLOCK, None, "r")
    assert blocked.to_response({ReleaseDecision.BLOCK: 451})[0] == 451
    assert blocked.to_response()[0] == DEFAULT_STATUS_MAP[ReleaseDecision.BLOCK] == 422
    response = release_response(blocked, status_map={ReleaseDecision.BLOCK: 403})
    assert isinstance(response, JSONResponse)
    assert response.status_code == 403
    assert json.loads(bytes(response.body))["decision"] == "block"


class _StatefulConflict(EffectIdConflict):
    def __init__(self, message: str, state: Any) -> None:
        super().__init__(message)
        self.state = state


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (_StatefulConflict("secret detail", "unknown"), "unknown"),
        (_StatefulConflict("secret detail", None), None),
        (EffectIdConflict("secret detail"), None),
    ],
)
async def test_an_effect_conflict_reports_the_effect_state_when_it_is_known(
    error: Exception, state: str | None
) -> None:
    api = make_app(make_runtime())

    @api.get("/conflict")
    async def conflict() -> Any:
        raise error

    async with client(api) as http:
        response = await http.get("/conflict")
    assert response.status_code == 409
    assert response.json() == {
        "error": "effect_id_conflict",
        "type": type(error).__name__,
        "effect_id": None,
        "state": state,
        "certainty": "unknown",
        "retry_safe": False,
    }
    assert "secret detail" not in response.text


def provider_app() -> Any:
    import httpx2

    from motif.agent import App

    app = App.development(audit=None, banner=False, summary=False)
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json={}))
    app.provider("svc", origins=["https://svc.example"], transport=transport, kind="service")
    return app


async def test_provider_clients_are_closed_when_the_request_run_ends() -> None:
    from motif.agent.bridge import http
    from motif.agent.bridge.http import clients_of

    app = provider_app()
    api = FastAPI()
    install(api, app)
    opened: list[Any] = []

    @api.get("/fetch")
    async def fetch(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, int]:
        handle = http.client(ctx, "svc")
        opened.append((clients_of(ctx), handle))
        response = await handle.get("https://svc.example/ping")
        return {"status": response.status_code}

    @api.get("/broken")
    async def broken(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, int]:
        opened.append((clients_of(ctx), http.client(ctx, "svc")))
        raise SdkError("secret detail")

    async with client(api) as served:
        assert (await served.get("/fetch")).json() == {"status": 200}
        assert (await served.get("/fetch")).status_code == 200
        assert (await served.get("/broken")).status_code == 500
    assert len(opened) == 3
    assert all(handle.is_closed for _, handle in opened)
    assert opened[0][0]._open == {}


async def test_an_app_run_inside_a_request_run_is_refused() -> None:
    app = provider_app()

    @app.agent
    async def inner(ctx: Context) -> str:
        return "inner"

    api = FastAPI()
    install(api, app)
    refusals: list[str] = []

    @api.get("/nested")
    async def nested(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, str]:
        try:
            await app.arun(inner)
        except SdkError as error:
            refusals.append(str(error))
            raise
        return {"result": "unexpected"}

    @api.get("/direct")
    async def direct(ctx: Annotated[Context, Depends(motif_context)]) -> dict[str, str]:
        return {"result": await inner(ctx)}

    async with client(api) as http:
        response = await http.get("/nested")
        assert response.status_code == 500
        assert response.json()["error"] == "sdk_error"
        assert (await http.get("/direct")).json() == {"result": "inner"}
    assert "call the agent directly with ctx, or use ctx.delegate" in refusals[0]
