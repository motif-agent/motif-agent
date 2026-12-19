import asyncio

CANCELLED = "cancelled"


def failure_reason(error: BaseException) -> str:
    return CANCELLED if isinstance(error, asyncio.CancelledError) else type(error).__name__


__all__ = [
    "CANCELLED",
    "failure_reason",
]
