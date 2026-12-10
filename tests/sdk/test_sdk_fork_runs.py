import asyncio
from typing import Any

import pytest

from forking_support import in_forked_child
from motif.agent.core.effects.errors import JournalUnavailable
from motif.agent.sdk import MODEL_ACTION, OperationKind, Runtime, register

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@register("crm", "update", key_scope="call")
async def update(name: str) -> dict[str, str]:
    return {"name": name}


async def echo(request: dict[str, Any]) -> dict[str, Any]:
    return request


def test_a_forked_child_cannot_start_a_run_on_a_journal_bound_to_its_parent() -> None:
    runtime = Runtime.development(models={"m": echo}, registered=[update])

    async def model_run() -> str:
        async with runtime.run("child") as ctx:
            await ctx.invoke(OperationKind.MODEL_CALL, "m", MODEL_ACTION, {"x": 1})
        return "ran"

    def child() -> str:
        try:
            return asyncio.run(model_run())
        except JournalUnavailable as refused:
            return str(refused)

    assert asyncio.run(model_run()) == "ran"
    message = in_forked_child(child)
    assert "was opened in process" in message
    assert "Build the runtime in each worker" in message


def test_a_forked_child_runs_when_no_journal_is_in_use() -> None:
    runtime = Runtime.development(models={"m": echo})

    async def model_run() -> str:
        async with runtime.run("child") as ctx:
            await ctx.invoke(OperationKind.MODEL_CALL, "m", MODEL_ACTION, {"x": 1})
        return "ran"

    assert in_forked_child(lambda: asyncio.run(model_run())) == "ran"
