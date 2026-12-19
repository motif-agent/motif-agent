import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from tystio.agent.app import App
from tystio.agent.ext.integrations.fastapi import install, release_response
from tystio.agent.ext.storage.postgres import PostgresEffectJournal
from tystio.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult

AUDIT_PATH = Path("/data/audit.jsonl")
FAQ = {
    "refunds": "Refunds are issued within 30 days of purchase.",
    "shipping": "Orders ship within two business days.",
}

tracer_provider = TracerProvider(resource=Resource.create())
tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))

app = App.development(
    audit=AUDIT_PATH,
    journal=PostgresEffectJournal(os.environ["DATABASE_URL"]),
    trace=tracer_provider,
    summary=False,
)


async def faq_model(request: dict) -> dict:
    return {"answer": FAQ.get(request["topic"], "")}


app.model("faq", faq_model)


@app.tool(name="refund.issue", key_scope="explicit")
async def issue_refund(order_id: str) -> dict:
    return {"order_id": order_id, "status": "refunded"}


@app.check("answer.present")
def answer_present(candidate: dict, evidence: list) -> bool:
    return bool(candidate["answer"].strip())


@app.agent(
    requires=["answer.present"],
    calls=[(OperationKind.MODEL_CALL, "faq", MODEL_ACTION)],
)
async def answer(ctx: Context, topic: str) -> ReleaseResult:
    candidate = await ctx.model("faq", {"topic": topic})
    return await ctx.release(candidate)


@app.agent(calls=[(OperationKind.TOOL_CALL, "refund", "issue")])
async def refund(ctx: Context, order_id: str) -> ReleaseResult:
    outcome = await ctx.call(
        "refund", "issue", {"order_id": order_id}, effect_id=f"refund-{order_id}"
    )
    return await ctx.release({"order_id": order_id, "effect": outcome.state.value})


def agent_app():
    return app.agent_app()


@asynccontextmanager
async def flush_spans(api: FastAPI) -> AsyncIterator[None]:
    yield
    tracer_provider.shutdown()


api = FastAPI(lifespan=flush_spans)
install(api, app)


@api.get("/healthz")
async def healthz() -> JSONResponse:
    health = await app.runtime.health()
    return JSONResponse({"ready": health.ready}, status_code=200 if health.ready else 503)


async def run_agent(agent: str, **inputs: str) -> JSONResponse:
    run_id = uuid.uuid4().hex
    response = release_response(await app.arun(agent, run_id=run_id, **inputs))
    response.headers["X-Run-Id"] = run_id
    return response


@api.get("/answer")
async def answer_endpoint(topic: str) -> JSONResponse:
    return await run_agent("answer", topic=topic)


@api.post("/refunds/{order_id}")
async def refund_endpoint(order_id: str) -> JSONResponse:
    return await run_agent("refund", order_id=order_id)
