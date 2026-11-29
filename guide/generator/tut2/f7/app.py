import json
import uuid
from typing import Any

from motif.agent.sdk import Runtime
from fastapi import FastAPI
from pydantic import BaseModel

from model import ModelFunction, support_model
from support_agent import no_pii, search_handbook, support_agent


class Question(BaseModel):
    question: str


def create_api(model: ModelFunction) -> FastAPI:
    runtime = Runtime.development(
        models={"support-model": model},
        agents=[support_agent],
        registered=[search_handbook],
        verifiers=[no_pii],
    )
    api = FastAPI()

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

    return api


api = create_api(support_model)
