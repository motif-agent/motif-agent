from typing import Any

from langchain_core.tools import tool

from tystio.agent.ext.integrations.langchain import LangChainTool
from tystio.agent.kernel.effects.ids import EffectIds
from tystio.agent.kernel.effects.outcome import EffectOutcome
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.kernel.operation import OperationKind


@tool(description="Add two numbers.")
def add(a: int, b: int) -> int:
    return a + b


class Context:
    run_id = "run-1"

    def __init__(self) -> None:
        self.used: list[str] = []
        self.sequences: dict[str, EffectIds] = {}

    def effect_ids(self, label: str) -> EffectIds:
        return self.sequences.setdefault(label, EffectIds(self.run_id, label))

    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any:
        raise NotImplementedError

    async def call(self, resource: str, action: str, value: Any, *, effect_id: str) -> Any:
        self.used.append(effect_id)
        return EffectOutcome(effect_id, EffectState.CONFIRMED, b"3")


async def test_two_mediated_wrappers_in_one_run_do_not_reuse_effect_ids() -> None:
    context = Context()
    route = LangChainTool(add, "calc", "add")
    await route.mediated(context).ainvoke({"a": 1, "b": 2})
    await route.mediated(context).ainvoke({"a": 1, "b": 2})
    assert context.used == ["c:=run-1:add:1", "c:=run-1:add:2"]
    other = Context()
    await route.mediated(other).ainvoke({"a": 1, "b": 2})
    assert other.used == ["c:=run-1:add:1"]
