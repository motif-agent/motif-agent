import pytest

from motif.agent.contracts import ParsedNumber, ParsedPeriod, ParsedQuantity
from motif.agent.core.values import json_value
from motif.packs.en import _tools, number, pack, period, quantity


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("2 years and 3 months", "P2Y3M"),
        ("1 year, 2 months", "P1Y2M"),
        ("1 year, and 2 months", "P1Y2M"),
        ("two years, three months and ten days", "P2Y3M10D"),
        ("Two Years", "P2Y"),
        ("three weeks", "P21D"),
        ("a fortnight", "P14D"),
        ("a year", "P1Y"),
        ("one day", "P1D"),
        ("18 months", "P18M"),
        ("twenty-one days", "P21D"),
        ("a year and a half", "P1Y6M"),
        ("A year and a half", "P1Y6M"),
        ("half a year", "P6M"),
        ("one and a half years", "P1Y6M"),
        ("2 and a half years, 3 days", "P2Y6M3D"),
        ("a year and a half and ten days", "P1Y6M10D"),
        ("a hundred and five days", "P105D"),
        ("1,000 days", "P1000D"),
    ],
)
def test_a_length_of_time_is_read(text: str, iso: str) -> None:
    assert period.parse(text).iso == iso


def test_a_period_keeps_its_span() -> None:
    reading = period.parse(" 3 months ")
    assert (reading.text, reading.start, reading.end) == ("3 months", 1, 9)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("an hour", "is not a length of time"),
        ("years", "is not a length of time"),
        ("3months", "is not a length of time"),
        ("3 months,", "is not a length of time"),
        ("", "is not a length of time"),
        ("3 months 3 months", "gives months twice"),
        ("2.5 years", "needs whole counts, not '2.5'"),
        ("and 3 months", "has no count in 'and 3'"),
        ("two and a half months", "has a half that is not a year"),
        ("half a day", "has a half that is not a year"),
        ("a month and a half", "has a half that is not a year"),
        ("a year and a half and 3 months", "gives months twice"),
        ("3 months and a year and a half", "gives months twice"),
        ("half a year and 2 months", "gives months twice"),
        ("half a year and a year", "gives years twice"),
        ("half year", "has no count in 'half'"),
        ("a year and", "is not a length of time"),
        ("a year, ", "is not a length of time"),
    ],
)
def test_text_that_is_not_a_length_of_time_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/en/period.py: text: .*{message}"):
        period.parse(text)


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("2.5 kg", "2.5", "kg"),
        ("2.5kg", "2.5", "kg"),
        ("3 Kilograms", "3", "kg"),
        ("three hundred grams", "300", "g"),
        ("30 square metres", "30", "m2"),
        ("30 square meters", "30", "m2"),
        ("30 m²", "30", "m2"),
        ("ten kilometers", "10", "km"),
        ("500 ml", "500", "mL"),
        ("1.5 L", "1.5", "L"),
        ("12 pounds", "12", "[lb_av]"),
        ("12 lbs", "12", "[lb_av]"),
        ("5 feet", "5", "[ft_i]"),
        ("6 inches", "6", "[in_i]"),
        ("3 sq ft", "3", "[sft_i]"),
        ("20 percent", "20", "%"),
        ("20 per cent", "20", "%"),
        ("20%", "20", "%"),
        ("a kilogram", "1", "kg"),
        ("A mile", "1", "[mi_i]"),
        ("an ounce", "1", "[oz_av]"),
        ("5 KG", "5", "kg"),
        ("5Kg", "5", "kg"),
        ("5 mL", "5", "mL"),
        ("5 KM", "5", "km"),
        ("5 CM", "5", "cm"),
        ("5 Kilograms", "5", "kg"),
        ("100 sq. ft.", "100", "[sft_i]"),
        ("100 sqft", "100", "[sft_i]"),
        ("100 Sq Ft", "100", "[sft_i]"),
        ("5 sq km", "5", "km2"),
        ("5 sq. m", "5", "m2"),
        ("5 ft.", "5", "[ft_i]"),
        ("3 m", "3", "m"),
        ("3 l", "3", "L"),
    ],
)
def test_an_amount_with_a_unit_is_read(text: str, value: str, unit: str) -> None:
    reading = quantity.parse(text)
    assert (str(reading.value), reading.unit) == (value, unit)


def test_a_quantity_keeps_its_span_and_approximation() -> None:
    reading = quantity.parse(" about 3 tonnes ")
    assert (reading.exact, reading.text, reading.start) == (False, "about 3 tonnes", 1)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("apple", "ends in no known unit"),
        ("5 tons", "ends in no known unit"),
        ("5 gallons", "ends in no known unit"),
        ("within", "ends in no known unit"),
        ("kg", "has no number before 'kg'"),
        ("many kilograms", "has no number before 'kilograms'"),
        ("5 G", "ends in no known unit"),
        ("5 M", "ends in no known unit"),
        ("5 Mm", "ends in no known unit"),
        ("5 MM", "ends in no known unit"),
        ("5 Mg", "ends in no known unit"),
        ("5 MG", "ends in no known unit"),
        ("5 ML", "ends in no known unit"),
        ("5 Ml", "ends in no known unit"),
        ("5 xsq ft", "has no number before 'ft'"),
        ("5.", "ends in no known unit"),
    ],
)
def test_text_without_a_number_and_unit_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=rf"^packs/en/quantity.py: text: .*{message}"):
        quantity.parse(text)


def test_only_text_is_read() -> None:
    for function in (period.parse, quantity.parse):
        with pytest.raises(ValueError, match=r"text: must be a string"):
            function(3)  # type: ignore[arg-type]


def test_the_pack_declares_its_canonical_tools() -> None:
    assert (pack.name, pack.group, pack.languages) == ("en", "language", ("en",))
    routes = {f"{d.registered.route[1]}.{d.registered.route[2]}" for d in pack.declarations.tools}
    assert routes == {
        "en.number.parse",
        "en.number.extract",
        "en.period.parse",
        "en.quantity.parse",
    }


async def test_the_tools_return_json_ready_values() -> None:
    assert (await _tools.parse_number("a million"))["value"] == "1000000"
    assert [item["value"] for item in await _tools.extract_numbers("5 or six")] == ["5", "6"]
    assert (await _tools.parse_period("a fortnight"))["value"] == "P14D"
    assert (await _tools.parse_quantity("12 pounds"))["unit"] == "[lb_av]"


def test_english_numbers_periods_and_quantities_fill_the_shared_contracts() -> None:
    for text in ("three hundred fifty million", "350 million"):
        reading = number.parse(text)
        assert isinstance(reading, ParsedNumber)
        assert json_value(reading)["value"] == "350000000"
    period_read = period.parse("1 year, 2 months")
    amount = quantity.parse("2.5 kg")
    assert isinstance(period_read, ParsedPeriod) and period_read.iso == "P1Y2M"
    assert isinstance(amount, ParsedQuantity)
    assert (str(amount.value), amount.unit) == ("2.5", "kg")


@pytest.mark.parametrize("text", ["about 3 days", "3 or so days", "roughly two years"])
def test_an_approximate_count_is_not_a_length_of_time(text: str) -> None:
    with pytest.raises(ValueError, match=r"^packs/en/period.py: text: .* needs an exact count"):
        period.parse(text)
