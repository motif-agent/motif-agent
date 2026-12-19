from collections.abc import Callable
from datetime import date
from typing import Any, cast

import pytest

from tystio.agent.sdk.testing import LINEAR_LIMIT, text_growth
from tystio.packs.ko import date as dates
from tystio.packs.ko import hangul, number, period, quantity, text

TODAY = date(2026, 12, 6)


def test_an_over_long_date_expression_is_left_to_the_model() -> None:
    assert dates.resolve("내일" + " " * 300, TODAY) is None


@pytest.mark.parametrize(
    ("piece", "suffix"),
    [
        ("삼억 ", ""),
        ("구천구백구십구조 ", ""),
        ("약 ", "5"),
        ("1,2", ""),
        ("1", ""),
        ("1.", ""),
        ("만", ""),
        ("일이삼사오육칠팔구십", ""),
    ],
)
def test_extracting_from_adversarial_text_takes_linear_time(piece: str, suffix: str) -> None:
    assert text_growth(number.extract, piece, suffix=suffix) < LINEAR_LIMIT


def transformed(running: str) -> None:
    hangul.compose(hangul.decompose(running))
    hangul.decompose(running, initials=True)
    text.normalize(running)


@pytest.mark.parametrize("piece", ["가", "ㄱㅏ", "ㅋ"])
def test_transforming_adversarial_text_takes_linear_time(piece: str) -> None:
    assert text_growth(transformed, piece) < LINEAR_LIMIT


def refusing(read: Callable[[str], object]) -> Callable[[str], None]:
    def refused(value: str) -> None:
        with pytest.raises(ValueError, match="longer than 256 characters"):
            read(value)

    return refused


def left_to_the_model(expression: str) -> None:
    assert dates.resolve(expression, TODAY) is None


@pytest.mark.parametrize(
    ("read", "prefix", "suffix"),
    [
        (refusing(number.parse), "1", "1"),
        (refusing(period.parse), "1", "일"),
        (refusing(quantity.parse), "1", "킬로"),
        (left_to_the_model, "", "내일"),
    ],
)
def test_long_values_are_refused_before_they_are_read(
    read: Callable[[str], object], prefix: str, suffix: str
) -> None:
    assert text_growth(read, " ", prefix=prefix, suffix=suffix) < LINEAR_LIMIT


def test_a_wrong_today_is_refused_even_for_a_long_expression() -> None:
    with pytest.raises(ValueError, match="today: must be a date"):
        dates.resolve("x" * 300, cast(Any, "2026-12-06"))
