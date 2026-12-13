import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADR = ROOT / "docs" / "adr"
SECTIONS = (
    "Problem",
    "Existing Solutions",
    "Why Insufficient",
    "Decision",
    "Complexity Cost",
    "Verification",
    "Removal Criteria",
)
RECORDS = sorted(ADR.glob("[0-9][0-9][0-9][0-9]-*.md"))


@pytest.mark.parametrize("record", RECORDS, ids=[record.stem for record in RECORDS])
def test_each_record_has_the_template_sections_in_order(record: Path) -> None:
    text = record.read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, re.MULTILINE)
    assert tuple(headings) == SECTIONS
    number = "NNNN" if record.stem.startswith("0000") else record.stem[:4]
    assert text.startswith(f"# {number}. ")
    assert re.search(r"^- 상태: ", text, re.MULTILINE)


def test_the_index_lists_every_record_but_the_template() -> None:
    index = (ADR / "README.md").read_text(encoding="utf-8")
    listed = re.findall(r"\]\(([0-9]{4}-[a-z0-9-]+\.md)\)", index)
    assert listed == [record.name for record in RECORDS if not record.name.startswith("0000")]
