from collections.abc import Callable
from datetime import UTC, datetime

Clock = Callable[[], datetime]


def wall_clock() -> datetime:
    """The current UTC time; the one place that reads it."""
    return datetime.now(UTC)


__all__ = ["Clock", "wall_clock"]
