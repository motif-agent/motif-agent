import pytest

from tystio.agent.blocks.citations import QUOTE_MISMATCH, citation_problem, comparable_documents


def problem_of(quote: str, text: str) -> str | None:
    return citation_problem("d1", quote, comparable_documents({"d1": text}))


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("fee is 150", "The annual fee is 1500 dollars"),
        ("fee is 1500", "The annual fee is 15000 dollars"),
        ("is not refund", "The deposit is not refundable here."),
        ("deposit is not", "The redeposit is not refundable."),
        ("Возврат невозможе", "Возврат невозможен."),
        ("αποζημίωση δεν", "Η αποζημίωση δενει."),
        ("수수료 150", "수수료 1500원을 냅니다."),
        ("price 12.5", "The price 12.50 applies."),
        ("marked q", "The marked q́ stays."),
    ],
)
def test_a_quote_that_cuts_a_word_or_a_number_is_a_mismatch(quote: str, text: str) -> None:
    assert quote in text
    assert problem_of(quote, text) == QUOTE_MISMATCH


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("fee is 1500", "The annual fee is 1500 dollars"),
        ("is not refundable", "The deposit is not refundable."),
        ("수수료 1500", "수수료 1500원을 냅니다."),
        ("환불은 결제 후 7일", "환불은 결제 후 7일 이내에 가능합니다."),
        ("결제 후 7일 이내에 가능", "환불은 결제 후 7일 이내에 가능합니다."),
        ("카드 환불 기간", "신용카드 환불 기간은 7일입니다."),
        ("退款须在七日内申请", "所有退款须在七日内申请完毕。"),
        ("7日以内に返金", "購入から7日以内に返金できます。"),
        ("annual fee", "Pay the (annual fee) now."),
    ],
)
def test_a_quote_with_clean_edges_is_accepted(quote: str, text: str) -> None:
    assert problem_of(quote, text) is None


def test_a_later_occurrence_with_clean_edges_backs_the_quote() -> None:
    text = "The fee is 1500 for members and the fee is 150 for guests."
    assert text.find("fee is 150") < text.rfind("fee is 150")
    assert problem_of("fee is 150", text) is None
    assert problem_of("fee is 150", "The fee is 1500 and the fee is 1501.") == QUOTE_MISMATCH


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("수수료 １５００원", "수수료 1500원을 냅니다."),
        ("수수료 1500원", "수수료 １５００원을 냅니다."),
        ("ＦＥＥ ＩＳ 1500", "THE FEE IS 1500 DOLLARS"),
        ("환불（７일）　가능", "환불(7일) 가능합니다."),
        ("the “refund” policy", 'Read the "refund" policy.'),
        ('the "refund" policy', "Read the “refund” policy."),
        ("the customer’s refund", "It is the customer's refund."),
        ("„Rückgabe‟ gilt", '"Rückgabe" gilt immer.'),
        ("and so on… refunds", "and so on... refunds apply"),
        ("and so on... refunds", "and so on… refunds apply"),
    ],
)
def test_width_quotes_and_the_ellipsis_are_folded_before_matching(quote: str, text: str) -> None:
    assert problem_of(quote, text) is None


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("수수료 １５０", "수수료 1500원을 냅니다."),
        ("fee is １５０", "The fee is 1500 dollars."),
        ("Refunds ... are given", "Refunds of the fee are given."),
        ("Refunds … are given", "Refunds of the fee are given."),
        ("«refund» policy", 'Read the "refund" policy.'),
    ],
)
def test_folding_keeps_the_boundary_rule_and_never_bridges_an_elision(
    quote: str, text: str
) -> None:
    assert problem_of(quote, text) == QUOTE_MISMATCH


FIGURES = (
    "Revenue was 1.5 million dollars this year. Rate 4.25% p.a. Total $12,000,000 approx. "
    "Fee is -30 USD and the cap is 1,500 USD. Pages 10-30 list COVID-19 cases."
)


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("5 million dollars", FIGURES),
        ("25% p.a. Total", FIGURES),
        ("000,000 approx", FIGURES),
        ("500 USD.", FIGURES),
        ("30 USD and", FIGURES),
        ("Revenue was 1", FIGURES),
        ("Total $12,000", FIGURES),
        ("the fee is 2", "So the fee is 2.5 euros."),
        ("5 euros in total", "The fee is 2.5 euros in total."),
        ("000 francs in total", "Le prix est 5'000 francs in total."),
        ("٥ ريال في المجموع", "الرسوم ١٫٥ ريال في المجموع"),
        ("50 points below zero", "It reached +50 points below zero."),
        ("40 degrees below zero", "It reached \u221240 degrees below zero."),
    ],
)
def test_a_quote_that_starts_or_stops_inside_a_number_is_a_mismatch(quote: str, text: str) -> None:
    assert quote in text
    assert problem_of(quote, text) == QUOTE_MISMATCH


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("1.5 million dollars", FIGURES),
        ("Rate 4.25% p.a.", FIGURES),
        ("$12,000,000 approx", FIGURES),
        ("-30 USD and", FIGURES),
        ("Fee is -30 USD", FIGURES),
        ("cap is 1,500 USD.", FIGURES),
        ("30 list COVID", FIGURES),
        ("19 cases.", FIGURES),
        ("the cap is 1,500", FIGURES),
    ],
)
def test_a_quote_of_whole_numbers_is_accepted(quote: str, text: str) -> None:
    assert problem_of(quote, text) is None
