import itertools
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from hypothesis_support import examples
from motif.agent.core.effects.journal import EffectMeta, JournalWrite
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.ext.storage.errors import JournalCorrupt
from motif.agent.ext.storage.journal import FileEffectJournal
from motif.agent.ext.storage.state_log import FileStateLog, StateLogCorrupt

META = EffectMeta((OperationKind.TOOL_CALL, "r", "a"), "0" * 64, RecoveryMode.NONE)
S = EffectState
_FILES = itertools.count(1)


@pytest.fixture(scope="module")
def directory(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("chainlog-fuzz")


@pytest.fixture(scope="module")
def valid_journal(directory: Path) -> bytes:
    path = directory / "valid.log"
    with FileEffectJournal(path) as journal:
        journal.begin("e1", META)
        journal.write_many(
            [JournalWrite("e1", S.AUTHORIZED), JournalWrite("e2", S.INTENT_RECORDED, META)]
        )
        journal.append("e1", S.DISPATCHED)
        journal.append("e1", S.CONFIRMED)
    return path.read_bytes()


@pytest.fixture(scope="module")
def prefixes(directory: Path, valid_journal: bytes) -> list[dict[str, tuple[EffectState, ...]]]:
    """What the journal holds after each of its first records, from none to all."""
    lines = valid_journal.splitlines(keepends=True)
    read = []
    for count in range(len(lines) + 1):
        with FileEffectJournal(owned_file(directory, b"".join(lines[:count]))) as prefix:
            read.append(histories(prefix))
    return read


def owned_file(directory: Path, content: bytes) -> Path:
    path = directory / f"fuzz-{next(_FILES)}.log"
    FileStateLog(path).close()
    path.write_bytes(content)
    return path


def histories(journal: FileEffectJournal) -> dict[str, tuple[EffectState, ...]]:
    return {
        effect_id: journal.history(effect_id)
        for effect_id in ("e1", "e2")
        if journal.state_of(effect_id)
    }


@examples(100)
@given(content=st.binary(max_size=200) | st.text(max_size=100).map(str.encode))
def test_a_log_of_arbitrary_bytes_is_refused_as_corrupt_or_read(
    directory: Path, content: bytes
) -> None:
    for kind, corrupt in ((FileStateLog, StateLogCorrupt), (FileEffectJournal, JournalCorrupt)):
        try:
            kind(owned_file(directory, content)).close()
        except corrupt:
            pass


@examples(150)
@given(data=st.data())
def test_an_edited_journal_replays_a_prefix_of_its_records_or_is_refused(
    directory: Path,
    valid_journal: bytes,
    prefixes: list[dict[str, tuple[EffectState, ...]]],
    data: st.DataObject,
) -> None:
    edited = bytearray(valid_journal)
    at = data.draw(st.integers(min_value=0, max_value=len(edited) - 1), label="at")
    width = data.draw(st.integers(min_value=0, max_value=2), label="width")
    edited[at : at + width] = data.draw(st.binary(max_size=2), label="bytes")
    try:
        journal = FileEffectJournal(owned_file(directory, bytes(edited)))
    except JournalCorrupt:
        return
    with journal:
        read = histories(journal)
    assert read in prefixes
