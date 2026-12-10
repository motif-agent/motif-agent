import pytest

from motif.agent.blocks.citations import QUOTE_MISMATCH, citation_problem, comparable_documents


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
