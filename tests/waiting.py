"""Waits in tests that end on an event or a condition, never on the wall clock."""

import asyncio
from collections.abc import Callable

DEADLINE_SECONDS = 5.0
SETTLING_TURNS = 20


async def park() -> None:
    """Wait until the task is cancelled."""
    await asyncio.Event().wait()


async def until(condition: Callable[[], bool]) -> None:
    """Yield to the loop until the condition holds; fail after DEADLINE_SECONDS."""
    async with asyncio.timeout(DEADLINE_SECONDS):
        while not condition():
            await asyncio.sleep(0)


async def run_ready_tasks() -> None:
    """Let every task that is ready run up to its next wait."""
    for _ in range(SETTLING_TURNS):
        await asyncio.sleep(0)
