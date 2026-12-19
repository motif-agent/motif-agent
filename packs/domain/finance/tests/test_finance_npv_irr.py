from decimal import Decimal

import pytest

from tystio.packs.finance import _common
from tystio.packs.finance.valuation import irr, npv

NPV = "valuation/npv.py"
IRR = "valuation/irr.py"

FLOWS = [-1000, 300, 400, 500]


def test_net_present_value_discounts_each_period() -> None:
    assert npv.calculate(Decimal("0.1"), [-1000, 500, 400, 300]) == Decimal("10.52")
    assert npv.calculate("0.1", ["-1000", "500", "400", "300"], places=4) == Decimal("10.5184")
    assert npv.calculate(0, FLOWS) == Decimal("200.00")
    assert npv.calculate("0.05", [100]) == Decimal("100.00")


def test_a_tiny_negative_value_rounds_to_plain_zero() -> None:
    assert str(npv.calculate(0, ["-0.001"])) == "0.00"


def test_the_internal_rate_of_return_makes_the_value_zero() -> None:
    rate = irr.calculate(FLOWS)
    assert rate == Decimal("0.08896339")
    assert npv.calculate(irr.calculate(FLOWS, places=12), FLOWS, places=6) == 0
    assert irr.calculate(FLOWS, places=2) == Decimal("0.09")


@pytest.mark.parametrize(
    ("flows", "rate"),
    [
        ([-1, 2], "1.00000000"),
        ([-100, 50], "-0.50000000"),
        ([-1, "1.275"], "0.27500000"),
        ([-1, "2.3", "-1.32"], "0.10000000"),
        (["-0.01", 1], "99.00000000"),
        ([-1, "0.011"], "-0.98900000"),
        ([100, -150], "0.50000000"),
    ],
)
def test_exact_and_bracketed_rates(flows: list[object], rate: str) -> None:
    assert irr.calculate(flows) == Decimal(rate)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: npv.calculate(-1, FLOWS), f"{NPV}: rate: must be greater than -1"),
        (lambda: npv.calculate("x", FLOWS), f"{NPV}: rate: 'x' is not a decimal number"),
        (lambda: npv.calculate(0, []), f"{NPV}: flows: must be a non-empty list"),
        (lambda: npv.calculate(0, "100"), f"{NPV}: flows: must be a non-empty list"),
        (lambda: npv.calculate(0, 100), f"{NPV}: flows: must be a non-empty list"),  # type: ignore[arg-type]
        (lambda: npv.calculate(0, [1, 0.5]), rf"{NPV}: flows\[1\]: must be a Decimal"),  # type: ignore[list-item]
        (lambda: npv.calculate(0, FLOWS, places=-1), f"{NPV}: places:"),
        (lambda: irr.calculate([1, 2]), f"{IRR}: flows: need both an inflow and an outflow"),
        (lambda: irr.calculate([-1, 0]), f"{IRR}: flows: need both an inflow and an outflow"),
        (lambda: irr.calculate([-1, "0.001"]), f"{IRR}: flows: no rate from -0.99 to 1000"),
        (lambda: irr.calculate([]), f"{IRR}: flows: must be a non-empty list"),
        (lambda: irr.calculate(FLOWS, places=20), f"{IRR}: places:"),
    ],
)
def test_bad_arguments_are_refused(call: object, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/finance/{message}"):
        call()  # type: ignore[operator]


def test_a_flow_too_large_to_round_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="too many digits"):
        npv.calculate("0", ["1e60"], places=12)


@pytest.mark.parametrize(
    ("flows", "rate"),
    [
        (["-1", "3.44", "-3.9268", "1.48824"], "0.06000000"),
        ([1, "-2.27", "1.288"], "0.12000000"),
        ([-1, "2.15", "-1.155"], "0.05000000"),
    ],
)
def test_the_lowest_of_several_close_roots_is_found(flows: list[object], rate: str) -> None:
    assert irr.calculate(flows) == Decimal(rate)  # type: ignore[arg-type]


def test_the_flow_count_is_capped() -> None:
    assert irr.calculate([-1000, *[1] * 999], places=2) == Decimal("-0.00")
    with pytest.raises(ValueError, match=f"^packs/finance/{IRR}: flows: must be at most 1000"):
        irr.calculate([-1001, *[1] * 1000])
    with pytest.raises(ValueError, match=f"^packs/finance/{NPV}: flows: must be at most 1000"):
        npv.calculate(0, [1] * 1001)


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: npv.calculate("1E+500000", [1, 1, 1]), f"{NPV}: rate: must have at most 50"),
        (lambda: npv.calculate("-0." + "9" * 600000, [1, 1]), f"{NPV}: rate: must be at most 128"),
        (lambda: npv.calculate("-0." + "9" * 600000, ["0", "0"]), f"{NPV}: rate: must be at"),
        (lambda: npv.calculate("0", ["0E-1000"]), rf"{NPV}: flows\[0\]: must have at most"),
        (lambda: npv.calculate("0", ["1" * 51]), rf"{NPV}: flows\[0\]: must have at most"),
        (lambda: npv.calculate("0", [10**101]), rf"{NPV}: flows\[0\]: must have at most"),
        (lambda: irr.calculate(["-1e999999", 1]), rf"{IRR}: flows\[0\]: must have at most"),
        (lambda: npv.calculate("-0." + "9" * 50, [1, 1, 1]), "_common.py: amount: .* too many"),
    ],
)
def test_numbers_beyond_the_bounds_are_value_errors(call: object, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/finance/{message}"):
        call()  # type: ignore[operator]


def test_bounded_extremes_still_compute() -> None:
    assert npv.calculate("-0." + "9" * 49, ["0", "0", "1E-100"], places=0) == 0
    assert npv.calculate("1E+100", ["1E+40", "1E+40"], places=0) == Decimal("1E+40")
    assert npv.calculate("0", ["0.00"]) == Decimal("0.00")


def test_decimal_signals_become_prefixed_value_errors() -> None:
    with (
        pytest.raises(
            ValueError, match=rf"^packs/finance/{NPV}: flows: out of range .*\(DivisionByZero\)$"
        ),
        _common.arithmetic(f"packs/finance/{NPV}", "flows"),
    ):
        Decimal(1) / 0
    with _common.arithmetic(f"packs/finance/{NPV}", "flows"):
        assert Decimal(1) / 3 == Decimal("0." + "3" * 50)


@pytest.mark.parametrize(
    ("flows", "rate"),
    [
        ([-1, "0.01"], "-0.99000000"),
        ([-1, "1001"], "1000.00000000"),
    ],
)
def test_roots_at_the_ends_of_the_grid_are_found(flows: list[object], rate: str) -> None:
    assert irr.calculate(flows) == Decimal(rate)  # type: ignore[arg-type]


def test_a_root_the_value_only_touches_between_grid_points_is_missed() -> None:
    with pytest.raises(ValueError, match=f"^packs/finance/{IRR}: flows: no rate from -0.99"):
        irr.calculate([-1, "2.2", "-1.21"])


def test_a_rate_or_value_that_rounds_to_zero_is_an_unsigned_zero_at_its_places() -> None:
    rate = irr.calculate(["-100", "100"])
    value = npv.calculate("0", ["-0.000000001"], places=8)
    for zero in (rate, value):
        assert zero == 0
        assert not zero.is_signed()
        assert zero.as_tuple().exponent == -irr.DEFAULT_PLACES
        assert format(zero, "f") == "0.00000000"
