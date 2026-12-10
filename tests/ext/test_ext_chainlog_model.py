import itertools
from pathlib import Path
from typing import Any

import pytest
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    invariant,
    precondition,
    rule,
)

from hypothesis_support import run_machine
from motif.agent.ext.storage.anchor import FileHeadAnchor
from motif.agent.ext.storage.errors import AnchorCorrupt
from motif.agent.ext.storage.state_log import FileStateLog, StateLogCorrupt, StateLogFailed

KEY = b"k" * 32
RECORDS = st.dictionaries(st.text(max_size=4), st.integers() | st.text(max_size=6), max_size=3)
_LOGS = itertools.count(1)


class CrashingAnchor(FileHeadAnchor):
    crash = False

    def record(self, sequence: int, head_hash: str) -> None:
        if self.crash:
            raise OSError("simulated crash before the anchor write")
        super().record(sequence, head_hash)


class ChainLogMachine(RuleBasedStateMachine):
    """Appends, crashes, tears and tampers an anchored state log on disk, then reopens it.

    A reopen yields exactly the complete records the anchor admits, or refuses the log.
    """

    def __init__(self, directory: Path) -> None:
        super().__init__()
        number = next(_LOGS)
        self.path = directory / f"state-{number}.log"
        self.anchor_path = directory / f"state-{number}.anchor"
        self.records: list[dict[str, Any]] = []
        self.anchored = 0
        self.torn_tail = False
        self.tampered = False
        self.refused = False
        self.anchor = CrashingAnchor(self.anchor_path, KEY)
        self.log: FileStateLog | None = FileStateLog(self.path, anchor=self.anchor)

    def teardown(self) -> None:
        if self.log is not None:
            self.log.close()

    def lines(self) -> list[bytes]:
        return self.path.read_bytes().splitlines(keepends=True)

    @precondition(lambda self: self.log is not None)
    @rule(record=RECORDS)
    def append(self, record: dict[str, Any]) -> None:
        assert self.log is not None
        self.log.append(record)
        self.records.append(record)
        self.anchored = len(self.records)
        self.torn_tail = False

    @precondition(lambda self: self.log is not None)
    @rule(record=RECORDS)
    def crash_before_the_anchor_write(self, record: dict[str, Any]) -> None:
        assert self.log is not None
        self.anchor.crash = True
        with pytest.raises(StateLogFailed, match="write failed"):
            self.log.append(record)
        self.records.append(record)
        self.torn_tail = False
        self.close()

    @precondition(lambda self: self.log is not None)
    @rule()
    def close(self) -> None:
        assert self.log is not None
        self.log.close()
        self.log = None

    @precondition(
        lambda self: self.log is None and self.records and not (self.torn_tail or self.tampered)
    )
    @rule(data=st.data())
    def tear_the_last_line(self, data: st.DataObject) -> None:
        content = self.path.read_bytes()
        last = len(self.lines()[-1])
        cut = data.draw(st.integers(min_value=1, max_value=last), label="cut")
        self.path.write_bytes(content[: len(content) - cut])
        self.records.pop()
        self.torn_tail = cut < last

    @precondition(
        lambda self: self.log is None and self.records and not (self.torn_tail or self.tampered)
    )
    @rule(data=st.data(), mask=st.integers(min_value=1, max_value=255))
    def flip_a_byte(self, data: st.DataObject, mask: int) -> None:
        content = bytearray(self.path.read_bytes())
        position = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[position] ^= mask
        self.path.write_bytes(bytes(content))
        if position == len(content) - 1:
            self.records.pop()
            self.torn_tail = True
        else:
            self.tampered = True

    @precondition(lambda self: self.log is None and not self.refused)
    @rule(data=st.data(), mask=st.integers(min_value=1, max_value=255))
    def flip_an_anchor_byte(self, data: st.DataObject, mask: int) -> None:
        content = bytearray(self.anchor_path.read_bytes())
        position = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[position] ^= mask
        self.anchor_path.write_bytes(bytes(content))
        self.anchor = CrashingAnchor(self.anchor_path, KEY)
        with pytest.raises(AnchorCorrupt):
            FileStateLog(self.path, anchor=self.anchor)
        self.refused = True

    @precondition(lambda self: self.log is None and not self.refused)
    @rule()
    def reopen(self) -> None:
        self.anchor = CrashingAnchor(self.anchor_path, KEY)
        if self.tampered or len(self.records) < self.anchored:
            with pytest.raises(StateLogCorrupt):
                FileStateLog(self.path, anchor=self.anchor)
            self.refused = True
            return
        self.log = FileStateLog(self.path, anchor=self.anchor)
        assert self.log.records() == tuple(self.records)
        assert self.log.recovered_partial_tail is self.torn_tail
        self.anchored = len(self.records)

    @precondition(lambda self: self.refused)
    @rule()
    def start_over(self) -> None:
        self.path.unlink()
        self.anchor_path.unlink()
        self.records, self.anchored = [], 0
        self.torn_tail = self.tampered = self.refused = False
        self.anchor = CrashingAnchor(self.anchor_path, KEY)
        self.log = FileStateLog(self.path, anchor=self.anchor)

    @invariant()
    def an_open_log_holds_the_records_written(self) -> None:
        if self.log is not None:
            assert self.log.records() == tuple(self.records)


def test_a_reopened_state_log_holds_its_admitted_records_or_is_refused(tmp_path: Path) -> None:
    run_machine(lambda: ChainLogMachine(tmp_path), 60, steps=20)
