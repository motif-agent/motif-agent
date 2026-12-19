import unicodedata

from hypothesis import given
from hypothesis import strategies as st

from hypothesis_support import examples
from tystio.agent.blocks.citations import (
    QUOTE_MISMATCH,
    citation_problem,
    comparable_documents,
    occurs_whole,
    quotable_text,
)
from tystio.agent.blocks.pii.service import DEFAULT_PATTERNS, detect, masked_text, passes_luhn

WORD = st.text(alphabet=st.characters(categories=("Lu", "Ll", "Lo", "Nd")), min_size=1, max_size=6)
WORDS = st.lists(WORD, min_size=1, max_size=12)
SPACES = st.sampled_from([" ", "  ", "　", "\n", "\t"])
QUOTE_MARKS = st.sampled_from(list("‘’“”＂…０Ａ"))


@examples(200)
@given(st.text(max_size=40) | st.lists(QUOTE_MARKS | SPACES | WORD, max_size=10).map("".join))
def test_quotable_text_is_already_quotable(text: str) -> None:
    once = quotable_text(text)
    assert quotable_text(once) == once


@examples(200)
@given(WORDS, st.data(), SPACES)
def test_a_quote_of_whole_words_is_found_in_its_document(
    words: list[str], data: st.DataObject, space: str
) -> None:
    start = data.draw(st.integers(min_value=0, max_value=len(words) - 1), label="start")
    stop = data.draw(st.integers(min_value=start + 1, max_value=len(words)), label="stop")
    document = space.join(words)
    quote = " ".join(words[start:stop])
    if unicodedata.category(quotable_text(quote)[0]).startswith("M"):
        return
    assert occurs_whole(quotable_text(quote), quotable_text(document))
    problem = citation_problem("d", quote, comparable_documents({"d": document}))
    assert problem in (None, "quote_too_short")


@examples(200)
@given(WORDS, st.data())
def test_a_quote_that_stops_inside_a_number_is_a_mismatch(
    words: list[str], data: st.DataObject
) -> None:
    digits = data.draw(st.integers(min_value=10, max_value=10**9), label="digits")
    document = " ".join([*words, f"{digits}원"])
    quote = " ".join([*words, str(digits)[:-1]])
    problem = citation_problem("d", quote, comparable_documents({"d": document}))
    assert problem in (QUOTE_MISMATCH, "quote_too_short")


def luhn_number(prefix: str) -> str:
    for last in "0123456789":
        if passes_luhn(prefix + last):
            return prefix + last
    raise AssertionError(prefix)


EMAILS = st.from_regex(r"[a-z][a-z0-9._]{0,8}@[a-z]{1,8}\.(com|kr|co\.kr)", fullmatch=True)
CARDS = st.from_regex(r"[1-9][0-9]{14}", fullmatch=True).map(luhn_number)
FILLER = st.text(alphabet=st.characters(categories=("Lo", "Zs")), max_size=8)


@examples(200)
@given(st.text(max_size=60) | st.lists(EMAILS | CARDS | FILLER | SPACES, max_size=6).map("".join))
def test_findings_are_ordered_disjoint_spans_that_masking_replaces(text: str) -> None:
    findings = detect(text, DEFAULT_PATTERNS)
    end = 0
    for finding in findings:
        assert end <= finding.start < finding.end <= len(text)
        end = finding.end
    masked = masked_text(text, findings, "#")
    assert len(masked) == len(text) - sum(f.end - f.start for f in findings) + len(findings)


@examples(200)
@given(st.lists(st.tuples(FILLER, EMAILS | CARDS), min_size=1, max_size=4))
def test_every_email_and_luhn_card_between_words_is_masked(parts: list[tuple[str, str]]) -> None:
    text = "".join(f"{filler} {secret} " for filler, secret in parts)
    masked = masked_text(text, detect(text, DEFAULT_PATTERNS), "#")
    for _, secret in parts:
        assert secret not in masked
