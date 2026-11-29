import json
import uuid
from typing import Any

from motif.agent.sdk import Runtime
from fastapi import FastAPI
from pydantic import BaseModel

from support_agent import support_agent


async def support_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": "연차는 입사 1년 후 15일이 부여됩니다."}


runtime = Runtime.development(
    models={"support-model": support_model},
    agents=[support_agent],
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
    }
