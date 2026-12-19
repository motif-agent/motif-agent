import glob
import itertools
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.fileio import NotOwnFile, lock_exclusive, open_regular
from tystio.agent.ext.storage.chainlog import CHAIN_FIELDS, ChainLog, ChainSpec, HeadAnchor
from tystio.agent.ext.storage.errors import PERSISTENCE_ERRORS, PERSISTENCE_POLICY
from tystio.agent.kernel.checks import require_count
from tystio.agent.kernel.effects.errors import IllegalTransition
from tystio.agent.kernel.effects.ids import STABLE_RUN_MARK
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.ports.journal import EffectMeta, JournalWrite

MODULE = "ext/storage/journal.py"

JOURNAL_ENTRY_FIELDS = frozenset({"kind", "effect_id", "state", "meta"})
JOURNAL_BODY_FIELDS = CHAIN_FIELDS | JOURNAL_ENTRY_FIELDS
JOURNAL_BATCH_KIND = "batch"
JOURNAL_BATCH_FIELDS = CHAIN_FIELDS | {"kind", "entries"}
JOURNAL_SNAPSHOT_KIND = "snapshot"
JOURNAL_SNAPSHOT_FIELDS = JOURNAL_BATCH_FIELDS | {"prev_auth"}
ARCHIVE_SUFFIX = ".archive"
DEFAULT_JOURNAL_MAX_BATCH = 64
SUPPORTED_RECOVERY_MODES = frozenset(mode.value for mode in RecoveryMode)
JOURNAL_SPEC = ChainSpec(
    module=MODULE,
    subject="journal",
    body_fields=JOURNAL_BODY_FIELDS,
    errors=PERSISTENCE_ERRORS,
    policy=PERSISTENCE_POLICY,
)


def encode_meta(meta: EffectMeta) -> dict[str, Any]:
    kind, resource, action = meta.route
    return {
        "route": [kind.value, resource, action],
        "payload_digest": meta.payload_digest,
        "recovery": meta.recovery.value,
    }


def decode_meta(raw: object) -> EffectMeta:
    if not isinstance(raw, dict) or set(raw) != {"route", "payload_digest", "recovery"}:
        raise ValueError(f"{MODULE}: meta: has unexpected fields")
    route = raw["route"]
    if not isinstance(route, list) or len(route) != 3 or not all(isinstance(p, str) for p in route):
        raise ValueError(f"{MODULE}: meta: route is not three strings")
    if not isinstance(raw["payload_digest"], str):
        raise ValueError(f"{MODULE}: meta: payload digest is not a string")
    if raw["recovery"] not in SUPPORTED_RECOVERY_MODES:
        raise ValueError(f"{MODULE}: meta: recovery mode {raw['recovery']!r} is not supported")
    return EffectMeta(
        (OperationKind(route[0]), route[1], route[2]),
        raw["payload_digest"],
        RecoveryMode(raw["recovery"]),
    )


def _drop_unswapped_archives(path: Path) -> None:
    """Remove an archive name left on the live file by a compaction that stopped before swapping."""
    # Why: compaction links the live file to its archive name, then swaps the snapshot in. A
    # crash between the two leaves the archive as a second name of the untouched live file,
    # which the one-link check would refuse forever; that name holds nothing of its own. The
    # live file's lock is held while looking, so a compaction still running elsewhere keeps
    # its archive, and the path must still name the locked file.
    try:
        descriptor = open_regular(path)
    except (FileNotFoundError, NotOwnFile):
        return
    try:
        try:
            lock_exclusive(descriptor, wait=False)
        except BlockingIOError:
            raise PERSISTENCE_ERRORS.locked(
                f"{MODULE}: {path}: journal is already open elsewhere"
            ) from None
        live = os.fstat(descriptor)
        try:
            named = os.lstat(path)
        except FileNotFoundError:
            return
        if (named.st_dev, named.st_ino) != (live.st_dev, live.st_ino):
            return
        for archive in path.parent.glob(f"{glob.escape(path.name)}.*{ARCHIVE_SUFFIX}"):
            try:
                kept = os.lstat(archive)
            except FileNotFoundError:
                continue
            if (kept.st_dev, kept.st_ino) == (live.st_dev, live.st_ino):
                archive.unlink(missing_ok=True)
    finally:
        os.close(descriptor)


class FileEffectJournal(ChainLog):
    replay_errors = (IllegalTransition, KeyError, ValueError, TypeError)
    blocking = True
    durable = True
    process_local = True

    def __init__(
        self,
        path: Path | str,
        anchor: HeadAnchor | None = None,
        *,
        require_anchor: bool = False,
        max_batch: int = DEFAULT_JOURNAL_MAX_BATCH,
    ) -> None:
        self._max_batch = require_count(MODULE, "max_batch", max_batch, at_least=1)
        self._effects = InMemoryJournal()
        self._snapshot_sequence: int | None = None
        self._compacted_on_open = 0
        _drop_unswapped_archives(Path(path))
        super().__init__(
            path,
            JOURNAL_SPEC,
            anchor=anchor,
            require_anchor=require_anchor,
        )
        try:
            self._compact_finished_calls()
        except BaseException:
            if not self._closed:
                self._release()
            raise

    @property
    def compacted_on_open(self) -> int:
        """How many settled per-call effects of finished runs the open dropped from the file."""
        return self._compacted_on_open

    def _compact_finished_calls(self) -> None:
        # Why: a per-call id that is not stable (no '=' run key) belongs to a run of an earlier
        # process, which ended when that process did; nothing can look it up again, so its
        # settled records only grow the file. Stable ids are what a resumed run looks up.
        with self._mutating:
            if not self._can_be_replaced():
                return
            dropped = sum(
                self._effects.discard_settled_calls(run_key)
                for run_key in self._effects.call_run_keys()
                if not run_key.startswith(STABLE_RUN_MARK)
            )
            if dropped == 0:
                return
            archive = self.path.with_name(f"{self.path.name}.{self._next_sequence}{ARCHIVE_SUFFIX}")
            snapshot = {
                "kind": JOURNAL_SNAPSHOT_KIND,
                "entries": self._snapshot_entries(),
                "prev_auth": self._last_auth,
            }
            try:
                staged = self._stage_replacement(snapshot, archive)
            except OSError as error:
                logging.getLogger(__name__).warning(
                    "%s: %s: kept the file as it is; compacting it failed: %s",
                    MODULE,
                    self.path,
                    error,
                )
                return
            try:
                self._adopt_replacement(*staged)
            except BaseException as error:
                error.add_note(
                    f"{MODULE}: {self.path}: the file was already replaced by its compacted "
                    f"snapshot and the old one kept as {archive}; the journal is closed"
                )
                raise
            self._compacted_on_open = dropped

    def _snapshot_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for effect_id in self._effects.effect_ids():
            history = self._effects.history(effect_id)
            meta = self._effects.meta_of(effect_id)
            entries.append(_entry_of(JournalWrite(effect_id, history[0], meta)))
            entries.extend(_entry_of(JournalWrite(effect_id, state)) for state in history[1:])
        return entries

    @property
    def max_batch(self) -> int:
        return self._max_batch

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        with self._mutating:
            self._require_open()
            self._effects.check_begin(effect_id)
            entry = _entry_of(JournalWrite(effect_id, EffectState.INTENT_RECORDED, meta))
            self._commit_record(entry)
            self._effects.begin(effect_id, meta)

    def append(self, effect_id: str, state: EffectState) -> None:
        with self._mutating:
            self._require_open()
            self._effects.check_append(effect_id, state)
            self._commit_record(_entry_of(JournalWrite(effect_id, state)))
            self._effects.append(effect_id, state)

    def write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]:
        with self._mutating:
            self._require_open()
            outcomes: list[Exception | None] = []
            accepted: list[JournalWrite] = []
            preview = InMemoryJournal()
            for write in writes:
                try:
                    self._preview(preview, write)
                except (IllegalTransition, KeyError) as refusal:
                    outcomes.append(refusal)
                else:
                    outcomes.append(None)
                    accepted.append(write)
            for batch in itertools.batched(accepted, self._max_batch):
                self._commit_writes(batch)
            return outcomes

    def _preview(self, preview: InMemoryJournal, write: JournalWrite) -> None:
        effect_id = write.effect_id
        if write.meta is not None:
            self._effects.check_begin(effect_id)
            preview.begin(effect_id, write.meta)
            return
        if preview.state_of(effect_id) is None:
            history = self._effects.history(effect_id)
            preview.begin(effect_id, self._effects.meta_of(effect_id))
            for state in history[1:]:
                preview.append(effect_id, state)
        preview.append(effect_id, write.state)

    def _commit_writes(self, writes: Sequence[JournalWrite]) -> None:
        if len(writes) == 1:
            self._commit_record(_entry_of(writes[0]))
        else:
            self._commit_record(
                {"kind": JOURNAL_BATCH_KIND, "entries": [_entry_of(write) for write in writes]}
            )
        for write in writes:
            self._apply(write)

    def _apply(self, write: JournalWrite) -> None:
        if write.meta is not None:
            self._effects.begin(write.effect_id, write.meta)
        else:
            self._effects.append(write.effect_id, write.state)

    def state_of(self, effect_id: str) -> EffectState | None:
        return self._effects.state_of(effect_id)

    def meta_of(self, effect_id: str) -> EffectMeta:
        return self._effects.meta_of(effect_id)

    def history(self, effect_id: str) -> tuple[EffectState, ...]:
        return self._effects.history(effect_id)

    def unfinished(self) -> tuple[str, ...]:
        return self._effects.unfinished()

    def discard_settled_calls(self, run_key: str) -> int:
        """Forget the settled per-call effects of ``run_key`` in memory; the file keeps them."""
        with self._mutating:
            return self._effects.discard_settled_calls(run_key)

    def _record_shapes(self) -> tuple[frozenset[str], ...]:
        return (JOURNAL_BODY_FIELDS, JOURNAL_BATCH_FIELDS, JOURNAL_SNAPSHOT_FIELDS)

    def _body_fields_of(self, record: Mapping[str, Any]) -> frozenset[str]:
        kind = record.get("kind")
        if kind == JOURNAL_BATCH_KIND:
            return JOURNAL_BATCH_FIELDS
        if kind == JOURNAL_SNAPSHOT_KIND:
            return JOURNAL_SNAPSHOT_FIELDS
        return JOURNAL_BODY_FIELDS

    def _chain_base_of(self, record: Mapping[str, Any]) -> tuple[object, object, object] | None:
        if record.get("kind") != JOURNAL_SNAPSHOT_KIND:
            return None
        sequence = record.get("seq")
        self._snapshot_sequence = sequence if type(sequence) is int else None
        return sequence, record.get("prev"), record.get("prev_auth")

    def _check_replacement(self, body: Mapping[str, Any]) -> None:
        rebuilt = InMemoryJournal()
        for entry in _entries_of(body, minimum=0):
            _apply_entry_to(rebuilt, entry)
        held = self._effects
        same = rebuilt.effect_ids() == held.effect_ids() and all(
            rebuilt.history(effect_id) == held.history(effect_id)
            and rebuilt.meta_of(effect_id) == held.meta_of(effect_id)
            for effect_id in held.effect_ids()
        )
        if not same:
            raise JOURNAL_SPEC.errors.corrupt(
                f"{MODULE}: {self.path}: the compacted journal does not hold the same effects"
            )

    def _apply_replayed(self, body: Mapping[str, Any]) -> None:
        kind = body["kind"]
        if kind == JOURNAL_SNAPSHOT_KIND:
            if body["seq"] != self._snapshot_sequence:
                raise ValueError(f"{MODULE}: snapshot: may only open the file")
            for entry in _entries_of(body, minimum=0):
                _apply_entry_to(self._effects, entry)
            return
        if kind != JOURNAL_BATCH_KIND:
            _apply_entry_to(self._effects, body)
            return
        for entry in _entries_of(body, minimum=2):
            _apply_entry_to(self._effects, entry)


def _entries_of(body: Mapping[str, Any], *, minimum: int) -> list[Mapping[str, Any]]:
    entries = body["entries"]
    if not isinstance(entries, list):
        raise ValueError(f"{MODULE}: {body['kind']}: entries are not a list")
    if len(entries) < minimum:
        raise ValueError(f"{MODULE}: batch: must carry at least two entries")
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != JOURNAL_ENTRY_FIELDS:
            raise ValueError(f"{MODULE}: {body['kind']}: entry has unexpected fields")
    return entries


def _apply_entry_to(effects: InMemoryJournal, entry: Mapping[str, Any]) -> None:
    effect_id = entry["effect_id"]
    if not isinstance(effect_id, str):
        raise ValueError(f"{MODULE}: effect_id: is not a string")
    state = EffectState(entry["state"])
    if entry["kind"] == "begin":
        if state is not EffectState.INTENT_RECORDED:
            raise ValueError(f"{MODULE}: begin: must record the intent state")
        effects.begin(effect_id, decode_meta(entry["meta"]))
    elif entry["kind"] == "append":
        if entry["meta"] is not None:
            raise ValueError(f"{MODULE}: append: must not carry meta")
        effects.append(effect_id, state)
    else:
        raise ValueError(f"{MODULE}: kind: unknown record kind")


def _entry_of(write: JournalWrite) -> dict[str, Any]:
    return {
        "kind": "append" if write.meta is None else "begin",
        "effect_id": write.effect_id,
        "state": write.state.value,
        "meta": None if write.meta is None else encode_meta(write.meta),
    }


__all__ = [
    "ARCHIVE_SUFFIX",
    "DEFAULT_JOURNAL_MAX_BATCH",
    "JOURNAL_SPEC",
    "FileEffectJournal",
    "decode_meta",
    "encode_meta",
]
