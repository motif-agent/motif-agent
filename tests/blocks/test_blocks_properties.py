from hypothesis import assume, given, settings
from hypothesis import strategies as st

from tystio.agent.blocks.chunk.service import spans

REPRODUCIBLE = settings(derandomize=True, database=None, deadline=None)
TEXT = st.text(alphabet=st.sampled_from("ab .\n가"), max_size=400)


@REPRODUCIBLE
@given(TEXT, st.integers(min_value=1, max_value=60), st.integers(min_value=0, max_value=30))
def test_chunks_cover_every_non_space_character_in_order(
    text: str, size: int, overlap: int
) -> None:
    assume(overlap <= size // 2)
    found = list(spans(text, size, overlap))
    covered = {index for start, end in found for index in range(start, end)}
    assert all(index in covered for index, letter in enumerate(text) if not letter.isspace())
    assert all(0 <= start < end <= len(text) and end - start <= size for start, end in found)
    assert [start for start, _ in found] == sorted({start for start, _ in found})
