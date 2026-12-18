from datetime import UTC, datetime


def wall_clock() -> datetime:
    """The current UTC time; the one place that reads it."""
    return datetime.now(UTC)


__all__ = ["wall_clock"]
