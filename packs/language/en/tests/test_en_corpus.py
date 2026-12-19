from pathlib import Path

import pytest

import golden_corpus
from golden_corpus import Line
from tystio.packs.en import number

CORPUS = Path(__file__).parent / "corpus"
NUMBERS = CORPUS / "number_extract.tsv"


@pytest.mark.parametrize("line", golden_corpus.cases(NUMBERS))
def test_number_extract_reads_the_corpus(line: Line) -> None:
    golden_corpus.check(line, golden_corpus.numbers(number.extract(line.text)))
