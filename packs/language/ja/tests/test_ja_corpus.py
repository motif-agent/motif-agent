from pathlib import Path

import pytest

import golden_corpus
from golden_corpus import Line
from motif.packs.ja import number, quantity

CORPUS = Path(__file__).parent / "corpus"
NUMBERS = CORPUS / "number_extract.tsv"


@pytest.mark.parametrize("line", golden_corpus.current(NUMBERS))
def test_number_extract_still_reads_the_corpus(line: Line) -> None:
    golden_corpus.check(line, golden_corpus.numbers(number.extract(line.text)))


@pytest.mark.parametrize("line", golden_corpus.corrections(NUMBERS))
def test_number_extract_reads_known_wrong_lines_correctly(line: Line) -> None:
    golden_corpus.check(
        line, golden_corpus.numbers(number.extract(line.text)), expected=line.correct
    )


QUANTITIES = CORPUS / "quantity_parse.tsv"


@pytest.mark.parametrize("line", golden_corpus.current(QUANTITIES))
def test_quantity_parse_still_reads_the_corpus(line: Line) -> None:
    golden_corpus.check(line, golden_corpus.quantity(quantity.parse, line.text))


@pytest.mark.parametrize("line", golden_corpus.corrections(QUANTITIES))
def test_quantity_parse_reads_known_wrong_lines_correctly(line: Line) -> None:
    golden_corpus.check(
        line, golden_corpus.quantity(quantity.parse, line.text), expected=line.correct
    )
