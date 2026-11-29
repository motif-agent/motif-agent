from collections.abc import Awaitable, Callable
from typing import Any

ModelFunction = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


async def support_model(request: dict[str, Any]) -> dict[str, Any]:
    if "담당자" in request["question"]:
        return {"text": "담당자 메일은 hr@example.com 입니다."}
    return {"text": f"문의 접수: {request['question']}"}
