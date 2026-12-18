import asyncio

import pytest

from motif.agent._internal.runtime.runs.loops import PerLoop


def test_each_event_loop_gets_its_own_value() -> None:
    made: list[object] = []

    def make() -> object:
        made.append(object())
        return made[-1]

    per_loop = PerLoop(make)

    async def twice() -> tuple[object, object]:
        return per_loop.get(), per_loop.get()

    first = asyncio.run(twice())
    second = asyncio.run(twice())
    assert first[0] is first[1]
    assert second[0] is second[1]
    assert first[0] is not second[0]
    assert len(made) == 2


def test_a_value_needs_a_running_loop() -> None:
    with pytest.raises(RuntimeError, match="no running event loop"):
        PerLoop(object).get()
