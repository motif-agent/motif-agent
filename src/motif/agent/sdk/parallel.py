import asyncio
import inspect
from collections.abc import Sequence
from typing import Any

from motif.agent.sdk.errors import SdkError


def _validated(calls: Sequence[Any]) -> None:
    for index, call in enumerate(calls):
        if callable(call) or inspect.isawaitable(call):
            continue
        for held in calls:
            if inspect.iscoroutine(held):
                held.close()
        raise SdkError(
            f"sdk/parallel.py: parallel: argument {index} must be a coroutine or a callable "
            f"returning one, not {type(call).__name__}"
        )


async def _result_of(call: Any) -> Any:
    produced = call() if callable(call) else call
    if not inspect.isawaitable(produced):
        raise SdkError(
            f"sdk/parallel.py: parallel: {call!r} returned {type(produced).__name__}, "
            "not an awaitable"
        )
    return await produced


def _close_unstarted(calls: Sequence[Any]) -> None:
    for call in calls:
        if inspect.iscoroutine(call) and inspect.getcoroutinestate(call) == inspect.CORO_CREATED:
            call.close()


async def run_parallel(calls: Sequence[Any]) -> list[Any]:
    _validated(calls)
    results: list[Any] = [None] * len(calls)

    async def collect(index: int, call: Any) -> None:
        results[index] = await _result_of(call)

    failure: BaseException | None = None
    try:
        async with asyncio.TaskGroup() as group:
            for index, call in enumerate(calls):
                group.create_task(collect(index, call))
    except BaseExceptionGroup as grouped:
        first, *rest = grouped.exceptions
        for other in rest:
            first.add_note(
                f"sdk/parallel.py: parallel: another call also failed: "
                f"{type(other).__name__}: {other}"
            )
        failure = first
    finally:
        _close_unstarted(calls)
    if failure is not None:
        raise failure
    return results
