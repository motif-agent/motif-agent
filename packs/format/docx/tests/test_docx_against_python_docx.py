"""Documents python-docx writes read back the same through this pack and through python-docx."""

import io
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.docx import body
from tystio.packs.docx._walk import Paragraph

docx = pytest.importorskip("docx")

CORPUS = settings(max_examples=200, derandomize=True, database=None, deadline=None)
TEXT = st.text(
    st.characters(
        codec="utf-8", exclude_categories=("Cc", "Cs", "Co", "Cn"), include_characters="\t\n"
    )
)
CELLS = st.integers(min_value=1, max_value=4).flatmap(
    lambda columns: st.lists(st.lists(TEXT, min_size=columns, max_size=columns), min_size=1)
)
BLOCKS = st.lists(
    st.one_of(
        st.tuples(st.just("paragraph"), TEXT),
        st.tuples(st.just("heading"), st.tuples(TEXT, st.integers(min_value=1, max_value=6))),
        st.tuples(st.just("table"), CELLS.map(lambda rows: rows[:5])),
    ),
    max_size=8,
)


def written(blocks: list[tuple[str, Any]]) -> bytes:
    document = docx.Document()
    for kind, content in blocks:
        if kind == "paragraph":
            document.add_paragraph(content)
        elif kind == "heading":
            document.add_heading(content[0], level=content[1])
        else:
            found = document.add_table(rows=len(content), cols=len(content[0]))
            for row, values in zip(found.rows, content, strict=True):
                for cell, value in zip(row.cells, values, strict=True):
                    cell.text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def by_python_docx(data: bytes) -> tuple[list[str], list[tuple[tuple[str, ...], ...]]]:
    document = docx.Document(io.BytesIO(data))
    tables = [
        tuple(tuple(cell.text for cell in row.cells) for row in t.rows) for t in document.tables
    ]
    return [paragraph.text for paragraph in document.paragraphs], tables


def by_pack(data: bytes) -> tuple[list[str], list[tuple[tuple[str, ...], ...]]]:
    found = body.extract(data)
    paragraphs = [block.text for block in found if isinstance(block, Paragraph)]
    return paragraphs, [block for block in found if not isinstance(block, Paragraph)]


@CORPUS
@given(BLOCKS)
def test_paragraphs_and_tables_python_docx_writes_read_back_as_python_docx_reads_them(
    blocks: list[tuple[str, Any]],
) -> None:
    data = written(blocks)
    assert by_pack(data) == by_python_docx(data)


def test_headings_keep_their_level_as_python_docx_names_it() -> None:
    document = docx.Document()
    for level in range(1, 7):
        document.add_heading(f"level {level}", level=level)
    buffer = io.BytesIO()
    document.save(buffer)
    levels = [b.heading for b in body.extract(buffer.getvalue()) if isinstance(b, Paragraph)]
    names = docx.Document(io.BytesIO(buffer.getvalue())).paragraphs
    assert [f"Heading {level}" for level in levels] == [p.style.name for p in names]


def test_a_merged_cell_keeps_its_text_once_where_python_docx_repeats_it() -> None:
    document = docx.Document()
    found = document.add_table(rows=1, cols=3)
    found.cell(0, 0).merge(found.cell(0, 1))
    found.cell(0, 0).text = "joined"
    found.cell(0, 2).text = "alone"
    buffer = io.BytesIO()
    document.save(buffer)
    _, [reference] = by_python_docx(buffer.getvalue())
    _, [table] = by_pack(buffer.getvalue())
    assert reference == (("joined", "joined", "alone"),)
    assert table == (("joined", "", "alone"),)
