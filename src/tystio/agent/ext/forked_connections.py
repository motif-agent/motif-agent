_PARKED: list[object] = []


def park(connection: object) -> None:
    """Keep a connection a forked child inherited referenced for good, so it never closes it."""
    _PARKED.append(connection)


def parked() -> tuple[object, ...]:
    return tuple(_PARKED)


__all__ = ["park", "parked"]
