import time
from datetime import date
from typing import Any, cast

import pytest

from motif.packs.ko import date as dates
from motif.packs.ko import hangul, number, period, quantity, text

TODAY = date(2026, 12, 6)
TIME_LIMIT_SECONDS = 10
ADVERSARIAL = 200_000


def test_an_over_long_date_expression_is_left_to_the_model() -> None:
    assert dates.resolve("내일" + " " * 300, TODAY) is None


@pytest.mark.parametrize(
    "running",
    [
        "삼억 " * (ADVERSARIAL // 3),
        "구천구백구십구조 " * (ADVERSARIAL // 9),
        "약 " * (ADVERSARIAL // 2) + "5",
        "1,2" * (ADVERSARIAL // 3),
        "1" * ADVERSARIAL,
        "1." * (ADVERSARIAL // 2),
        "만" * ADVERSARIAL,
        "일이삼사오육칠팔구십" * (ADVERSARIAL // 10),
    ],
)
def test_extracting_from_adversarial_text_takes_linear_time(running: str) -> None:
    started = time.perf_counter()
    number.extract(running)
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


@pytest.mark.parametrize(
    "running", ["가" * ADVERSARIAL, "ㄱㅏ" * (ADVERSARIAL // 2), "ㅋ" * ADVERSARIAL]
)
def test_transforming_adversarial_text_takes_linear_time(running: str) -> None:
    started = time.perf_counter()
    hangul.compose(hangul.decompose(running))
    hangul.decompose(running, initials=True)
    text.normalize(running)
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


def test_long_values_are_refused_before_they_are_read() -> None:
    gap = " " * ADVERSARIAL
    for read, value in [
        (number.parse, f"1{gap}1"),
        (period.parse, f"1{gap}일"),
        (quantity.parse, f"1{gap}킬로"),
    ]:
        started = time.perf_counter()
        with pytest.raises(ValueError, match="longer than 256 characters"):
            read(value)
        assert time.perf_counter() - started < TIME_LIMIT_SECONDS
    started = time.perf_counter()
    assert dates.resolve(f"{gap}내일", TODAY) is None
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


def test_a_wrong_today_is_refused_even_for_a_long_expression() -> None:
    with pytest.raises(ValueError, match="today: must be a date"):
        dates.resolve("x" * 300, cast(Any, "2026-12-06"))
