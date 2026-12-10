"""Time work at two sizes at the same moment, so the load on the machine cancels out."""

import math
import time
import timeit
from collections.abc import Callable
from functools import partial

GROWTH = 8
LINEAR_LIMIT = GROWTH**1.5
SMALL_TEXT = 5_000
REPEATS = 5
MIN_SECONDS = 0.005


def size_growth(prepare: Callable[[int], Callable[[], object]]) -> float:
    """How many times longer the work ``prepare(GROWTH)`` returns takes than ``prepare(1)``."""
    # Why: the CPU time of this process leaves out other processes competing for the machine.
    small = timeit.Timer(prepare(1), timer=time.process_time)
    large = timeit.Timer(prepare(GROWTH), timer=time.process_time)
    number = 1
    while small.timeit(number) < MIN_SECONDS:
        number *= 2
    fastest_small = fastest_large = math.inf
    for _ in range(REPEATS):
        fastest_small = min(fastest_small, small.timeit(number))
        fastest_large = min(fastest_large, large.timeit(number))
    return fastest_large / fastest_small


def text_growth(
    read: Callable[[str], object],
    piece: str,
    *,
    prefix: str = "",
    suffix: str = "",
    small: int = SMALL_TEXT,
) -> float:
    """How many times longer ``read`` takes when ``piece`` repeats GROWTH times as often."""
    count = max(1, small // len(piece))
    return size_growth(lambda times: partial(read, prefix + piece * (count * times) + suffix))
