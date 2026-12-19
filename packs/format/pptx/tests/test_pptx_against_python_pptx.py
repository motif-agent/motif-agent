"""Presentations python-pptx writes read back the same through this pack and through python-pptx."""

import io
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.packs.pptx import slide

pptx = pytest.importorskip("pptx")
util = pytest.importorskip("pptx.util")

CORPUS = settings(max_examples=150, derandomize=True, database=None, deadline=None)
TITLE_ONLY = 5
BLANK = 6
TEXT = st.text(
    st.characters(
        codec="utf-8", exclude_categories=("Cc", "Cs", "Co", "Cn"), include_characters="\n"
    ),
    min_size=1,
).filter(str.strip)
CELLS = st.integers(min_value=1, max_value=3).flatmap(
    lambda columns: st.lists(
        st.lists(TEXT, min_size=columns, max_size=columns), min_size=1, max_size=3
    )
)
SLIDES = st.lists(
    st.fixed_dictionaries(
        {
            "title": st.none() | TEXT,
            "shapes": st.lists(
                st.tuples(st.just("text"), TEXT) | st.tuples(st.just("table"), CELLS), max_size=4
            ),
            "notes": st.none() | TEXT,
        }
    ),
    min_size=1,
    max_size=4,
)


def written(slides: list[dict[str, Any]]) -> bytes:
    deck = pptx.Presentation()
    inch = util.Inches(1)
    for spec in slides:
        layout = deck.slide_layouts[BLANK if spec["title"] is None else TITLE_ONLY]
        page = deck.slides.add_slide(layout)
        if spec["title"] is not None:
            page.shapes.title.text = spec["title"]
        for kind, content in spec["shapes"]:
            if kind == "text":
                page.shapes.add_textbox(inch, inch, inch, inch).text_frame.text = content
            else:
                shape = page.shapes.add_table(len(content), len(content[0]), inch, inch, inch, inch)
                for row, values in zip(shape.table.rows, content, strict=True):
                    for cell, value in zip(row.cells, values, strict=True):
                        cell.text = value
        if spec["notes"] is not None:
            page.notes_slide.notes_text_frame.text = spec["notes"]
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


def by_python_pptx(data: bytes) -> list[tuple[Any, ...]]:
    """Title, then text frames and tables in drawing order, then notes, as this pack groups them."""
    found = []
    for page in pptx.Presentation(io.BytesIO(data)).slides:
        title = page.shapes.title.text if page.shapes.title is not None else None
        content: list[Any] = []
        for shape in page.shapes:
            if shape.has_table:
                rows = shape.table.rows
                content.append(tuple(tuple(cell.text for cell in row.cells) for row in rows))
            elif shape.has_text_frame and shape != page.shapes.title:
                content.append(shape.text_frame.text)
        notes = page.notes_slide.notes_text_frame.text if page.has_notes_slide else None
        found.append((title, tuple(content), notes))
    return found


def by_pack(data: bytes) -> list[tuple[Any, ...]]:
    return [(page.title, page.content, page.notes) for page in slide.extract(data, notes=True)]


@CORPUS
@given(SLIDES)
def test_titles_text_tables_and_notes_read_back_as_python_pptx_reads_them(
    slides: list[dict[str, Any]],
) -> None:
    data = written(slides)
    assert by_pack(data) == by_python_pptx(data)
