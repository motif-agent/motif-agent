import json
import uuid
from typing import Any

from motif.agent.sdk import Runtime
from fastapi import FastAPI
from pydantic import BaseModel

from support_agent import NoPhoneNumber, search_handbook, support_agent


async def support_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"규정: {request['evidence'][0]}"}


runtime = Runtime.development(
    models={"support-model": support_model},
    agents=[support_agent],
    registered=[search_handbook],
    verifiers=[NoPhoneNumber()],
)
api = FastAPI()


class Question(BaseModel):
    question: str


@api.post("/answer")
async def answer(body: Question) -> dict[str, Any]:
    run_id = f"req-{uuid.uuid4().hex}"
    async with runtime.run(run_id) as ctx:
        result = await support_agent(ctx, body.question)
    return {
        "run_id": run_id,
        "decision": result.decision,
        "reason": result.reason,
        "answer": json.loads(result.content)["answer"] if result.content else None,
        "diagnostics": [d.code for d in result.diagnostics],
    }
