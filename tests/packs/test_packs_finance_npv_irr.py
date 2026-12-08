from decimal import Decimal

import pytest

from motif.packs.finance import irr, npv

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
        (lambda: npv.calculate(-1, FLOWS), "npv.py: rate: must be greater than -1"),
        (lambda: npv.calculate("x", FLOWS), "npv.py: rate: 'x' is not a decimal number"),
        (lambda: npv.calculate(0, []), "npv.py: flows: must be a non-empty list"),
        (lambda: npv.calculate(0, "100"), "npv.py: flows: must be a non-empty list"),
        (lambda: npv.calculate(0, 100), "npv.py: flows: must be a non-empty list"),  # type: ignore[arg-type]
        (lambda: npv.calculate(0, [1, 0.5]), r"npv.py: flows\[1\]: must be a Decimal"),  # type: ignore[list-item]
        (lambda: npv.calculate(0, FLOWS, places=-1), "npv.py: places:"),
        (lambda: irr.calculate([1, 2]), "irr.py: flows: need both an inflow and an outflow"),
        (lambda: irr.calculate([-1, 0]), "irr.py: flows: need both an inflow and an outflow"),
        (lambda: irr.calculate([-1, "0.001"]), "irr.py: flows: no rate from -0.99 to 1000"),
        (lambda: irr.calculate([]), "irr.py: flows: must be a non-empty list"),
        (lambda: irr.calculate(FLOWS, places=20), "irr.py: places:"),
    ],
)
def test_bad_arguments_are_refused(call: object, message: str) -> None:
    with pytest.raises(ValueError, match=f"^packs/finance/{message}"):
        call()  # type: ignore[operator]


def test_a_flow_too_large_to_round_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="too many digits"):
        npv.calculate("0", ["1e60"], places=12)
