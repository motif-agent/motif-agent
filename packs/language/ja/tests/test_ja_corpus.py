from pathlib import Path

import pytest

import golden_corpus
from golden_corpus import Line
from tystio.packs.ja import number, quantity

CORPUS = Path(__file__).parent / "corpus"
NUMBERS = CORPUS / "number_extract.tsv"


@pytest.mark.parametrize("line", golden_corpus.cases(NUMBERS))
def test_number_extract_reads_the_corpus(line: Line) -> None:
    golden_corpus.check(line, golden_corpus.numbers(number.extract(line.text)))


QUANTITIES = CORPUS / "quantity_parse.tsv"


@pytest.mark.parametrize("line", golden_corpus.cases(QUANTITIES))
def test_quantity_parse_reads_the_corpus(line: Line) -> None:
    golden_corpus.check(line, golden_corpus.quantity(quantity.parse, line.text))
