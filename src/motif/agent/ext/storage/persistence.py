import hmac
import itertools
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, TypeAliasType, get_args, get_origin, get_type_hints

from motif.agent.core.digest import canonical_bytes, canonical_json, digest_of_bytes, strict_json
from motif.agent.core.effects import (
    EffectMeta,
    EffectState,
    IllegalTransition,
    InMemoryJournal,
    JournalWrite,
    RecoveryMode,
)
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.signing import hmac_matches, hmac_tag
from motif.agent.ext.fileio import (
    NotOwnFile,
    fsync_directory,
    make_owner_only_directory,
    read_owned,
    replace_file,
)
from motif.agent.ext.storage.chainlog import (
    CHAIN_FIELDS,
    GENESIS_HASH,
    HASH_PATTERN,
    Anchor,
    AnchorFault,
    ChainErrors,
    ChainLog,
    ChainPolicy,
    HeadAnchor,
)
from motif.agent.sdk.security.config import MIN_SIGNING_KEY_BYTES

MODULE = "ext/storage/persistence.py"

RECORD_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
RECORD_SUFFIX = ".json"
ANCHOR_FIELDS = frozenset({"sequence", "head_hash", "previous_mac", "mac"})
RECORD_AUTH_LABEL = "record-auth"
ANCHOR_TEMPORARY_PREFIX = ".tmp-anchor-"
TEMPORARY_PREFIX = ".tmp-"
JOURNAL_ENTRY_FIELDS = frozenset({"kind", "effect_id", "state", "meta"})
JOURNAL_BODY_FIELDS = CHAIN_FIELDS | JOURNAL_ENTRY_FIELDS
JOURNAL_BATCH_KIND = "batch"
JOURNAL_BATCH_FIELDS = CHAIN_FIELDS | {"kind", "entries"}
DEFAULT_JOURNAL_MAX_BATCH = 64
SUPPORTED_RECOVERY_MODES = frozenset(mode.value for mode in RecoveryMode)


class PersistenceError(Exception): ...


class JournalCorrupt(PersistenceError): ...


class JournalLocked(PersistenceError): ...


class JournalClosed(PersistenceError): ...


class AnchorViolation(PersistenceError): ...


class TailTruncated(AnchorViolation): ...


class AnchorMismatch(AnchorViolation): ...


class AnchorMissing(AnchorViolation): ...


class TailUnauthenticated(AnchorViolation): ...


class AnchorCorrupt(AnchorViolation): ...


class AnchorRegression(AnchorViolation): ...


class RecordCorrupt(PersistenceError): ...


class InvalidRecordKey(PersistenceError): ...


def encode_meta(meta: EffectMeta) -> dict[str, Any]:
    kind, resource, action = meta.route
    return {
        "route": [kind.value, resource, action],
        "payload_digest": meta.payload_digest,
        "recovery": meta.recovery.value,
    }


def decode_meta(raw: object) -> EffectMeta:
    if not isinstance(raw, dict) or set(raw) != {"route", "payload_digest", "recovery"}:
        raise ValueError(f"{MODULE}: meta has unexpected fields")
    route = raw["route"]
    if not isinstance(route, list) or len(route) != 3 or not all(isinstance(p, str) for p in route):
        raise ValueError(f"{MODULE}: route is not three strings")
    if not isinstance(raw["payload_digest"], str):
        raise ValueError(f"{MODULE}: payload digest is not a string")
    if raw["recovery"] not in SUPPORTED_RECOVERY_MODES:
        raise ValueError(f"{MODULE}: recovery mode is not supported: {raw['recovery']!r}")
    return EffectMeta(
        (OperationKind(route[0]), route[1], route[2]),
        raw["payload_digest"],
        RecoveryMode(raw["recovery"]),
    )


def persistence_anchor_fault(fault: AnchorFault, message: str) -> Exception:
    kinds: dict[AnchorFault, type[AnchorViolation]] = {
        AnchorFault.TRUNCATED: TailTruncated,
        AnchorFault.MISMATCH: AnchorMismatch,
        AnchorFault.AHEAD: AnchorMismatch,
        AnchorFault.MISSING: AnchorMissing,
        AnchorFault.UNAUTHENTICATED: TailUnauthenticated,
    }
    return kinds[fault](message)


PERSISTENCE_ERRORS = ChainErrors(
    corrupt=JournalCorrupt,
    locked=JournalLocked,
    closed=JournalClosed,
    anchor_fault=persistence_anchor_fault,
)


def persistence_policy(subject: str, body_fields: frozenset[str]) -> ChainPolicy:
    return ChainPolicy(
        module=MODULE,
        subject=subject,
        body_fields=body_fields,
        errors=PERSISTENCE_ERRORS,
        max_records_ahead_of_anchor=1,
        adopt_unanchored_records=True,
        catch_up_anchor_on_open=True,
    )


class FileEffectJournal(ChainLog):
    replay_errors = (IllegalTransition, KeyError, ValueError, TypeError)
    blocking = True
    process_local = True

    def __init__(
        self,
        path: Path | str,
        anchor: HeadAnchor | None = None,
        *,
        require_anchor: bool = False,
        max_batch: int = DEFAULT_JOURNAL_MAX_BATCH,
    ) -> None:
        if max_batch < 1:
            raise ValueError(f"{MODULE}: {path}: max_batch must be at least 1")
        self._max_batch = max_batch
        self._effects = InMemoryJournal()
        super().__init__(
            path,
            persistence_policy("journal", JOURNAL_BODY_FIELDS),
            anchor=anchor,
            require_anchor=require_anchor,
        )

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
            return self._write_many(writes)

    def _write_many(self, writes: Sequence[JournalWrite]) -> Sequence[Exception | None]:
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

    def _record_shapes(self) -> tuple[frozenset[str], ...]:
        return (JOURNAL_BODY_FIELDS, JOURNAL_BATCH_FIELDS)

    def _body_fields_of(self, record: Mapping[str, Any]) -> frozenset[str]:
        if record.get("kind") == JOURNAL_BATCH_KIND:
            return JOURNAL_BATCH_FIELDS
        return JOURNAL_BODY_FIELDS

    def _apply_replayed(self, body: Mapping[str, Any]) -> None:
        if body["kind"] != JOURNAL_BATCH_KIND:
            self._apply_entry(body)
            return
        entries = body["entries"]
        if not isinstance(entries, list) or len(entries) < 2:
            raise ValueError(f"{MODULE}: batch must carry at least two entries")
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != JOURNAL_ENTRY_FIELDS:
                raise ValueError(f"{MODULE}: batch entry has unexpected fields")
            self._apply_entry(entry)

    def _apply_entry(self, entry: Mapping[str, Any]) -> None:
        effect_id = entry["effect_id"]
        if not isinstance(effect_id, str):
            raise ValueError(f"{MODULE}: effect id is not a string")
        state = EffectState(entry["state"])
        if entry["kind"] == "begin":
            if state is not EffectState.INTENT_RECORDED:
                raise ValueError(f"{MODULE}: begin must record the intent state")
            self._effects.begin(effect_id, decode_meta(entry["meta"]))
        elif entry["kind"] == "append":
            if entry["meta"] is not None:
                raise ValueError(f"{MODULE}: append must not carry meta")
            self._effects.append(effect_id, state)
        else:
            raise ValueError(f"{MODULE}: unknown record kind")


def _entry_of(write: JournalWrite) -> dict[str, Any]:
    return {
        "kind": "append" if write.meta is None else "begin",
        "effect_id": write.effect_id,
        "state": write.state.value,
        "meta": None if write.meta is None else encode_meta(write.meta),
    }


class MonotonicCounter(Protocol):
    def current(self) -> int: ...

    def advance_to(self, value: int) -> None: ...


@dataclass(frozen=True)
class StoredAnchor:
    anchor: Anchor
    previous_mac: str
    mac: str


class FileHeadAnchor:
    def __init__(
        self,
        path: Path | str,
        key: bytes,
        *,
        domain: str = "head-anchor",
        counter: MonotonicCounter | None = None,
    ) -> None:
        """Logs that share a key need a domain each, or one log and its anchor pass for another."""
        if not isinstance(key, bytes) or len(key) < MIN_SIGNING_KEY_BYTES:
            raise ValueError(f"{MODULE}: key: must be at least {MIN_SIGNING_KEY_BYTES} bytes")
        self._path = Path(path)
        self._key = key
        self._domain = domain
        self._counter = counter
        self._synchronized = False
        self._last_seen: StoredAnchor | None = None

    def load(self) -> Anchor | None:
        stored = self._read()
        self._last_seen = stored
        self._synchronized = True
        floor = 0 if stored is None else stored.anchor.sequence
        if self._counter is not None and self._counter.current() > floor:
            raise AnchorRegression(
                f"{MODULE}: {self._path}: anchor sequence {floor} is behind the "
                "external "
                f"counter {self._counter.current()}"
            )
        return None if stored is None else stored.anchor

    def record(self, sequence: int, head_hash: str) -> None:
        if isinstance(sequence, bool) or not isinstance(sequence, int):
            raise ValueError(f"{MODULE}: {self._path}: sequence is not an integer")
        if not HASH_PATTERN.fullmatch(head_hash):
            raise ValueError(f"{MODULE}: {self._path}: head hash is not lowercase sha256 hex")
        if not self._synchronized:
            self.load()
        current = self._read()
        if current != self._last_seen:
            raise AnchorCorrupt(
                f"{MODULE}: {self._path}: anchor file changed since it was last read or written"
            )
        if sequence < 0:
            raise ValueError(f"{MODULE}: {self._path}: sequence is negative")
        if current is not None and sequence <= current.anchor.sequence:
            raise AnchorRegression(
                f"{MODULE}: {self._path}: sequence {sequence} does not exceed "
                f"{current.anchor.sequence}"
            )
        previous_mac = GENESIS_HASH if current is None else current.mac
        stored = StoredAnchor(
            Anchor(sequence, head_hash), previous_mac, self._mac(sequence, head_hash, previous_mac)
        )
        self._replace_atomically(stored)
        if self._counter is not None and sequence > 0:
            self._counter.advance_to(sequence)

    def authenticate_record(self, sequence: int, previous_auth: str, record_hash: str) -> str:
        return hmac_tag(self._key, self._record_payload(sequence, previous_auth, record_hash))

    def record_is_authentic(
        self, sequence: int, previous_auth: str, record_hash: str, tag: str
    ) -> bool:
        return hmac_matches(
            self._key, self._record_payload(sequence, previous_auth, record_hash), tag
        )

    def _record_payload(self, sequence: int, previous_auth: str, record_hash: str) -> bytes:
        return canonical_bytes(
            [RECORD_AUTH_LABEL, self._domain, sequence, previous_auth, record_hash]
        )

    def _mac(self, sequence: int, head_hash: str, previous_mac: str) -> str:
        return hmac_tag(
            self._key,
            canonical_bytes([self._domain, sequence, head_hash, previous_mac]),
        )

    def _corrupt(self, reason: str) -> AnchorCorrupt:
        return AnchorCorrupt(f"{MODULE}: {self._path}: {reason}")

    def _read(self) -> StoredAnchor | None:
        try:
            raw = read_owned(self._path)
        except FileNotFoundError:
            return None
        except NotOwnFile as refused:
            raise self._corrupt(f"anchor file is not trusted: {refused}") from refused
        try:
            document = strict_json(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise self._corrupt("anchor is not valid JSON") from None
        if not isinstance(document, dict) or set(document) != ANCHOR_FIELDS:
            raise self._corrupt("anchor has unexpected fields")
        sequence = document["sequence"]
        head_hash = document["head_hash"]
        previous_mac = document["previous_mac"]
        mac = document["mac"]
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
            raise self._corrupt("anchor sequence is not a non-negative integer")
        if not all(isinstance(text, str) for text in (head_hash, previous_mac, mac)):
            raise self._corrupt("anchor hashes are not strings")
        if not hmac.compare_digest(self._mac(sequence, head_hash, previous_mac), mac):
            raise self._corrupt("anchor mac does not verify")
        return StoredAnchor(Anchor(sequence, head_hash), previous_mac, mac)

    def _replace_atomically(self, stored: StoredAnchor) -> None:
        document = canonical_json(
            {
                "sequence": stored.anchor.sequence,
                "head_hash": stored.anchor.head_hash,
                "previous_mac": stored.previous_mac,
                "mac": stored.mac,
            }
        )
        replace_file(self._path, document.encode("utf-8"), ANCHOR_TEMPORARY_PREFIX)
        self._last_seen = stored
        fsync_directory(self._path.resolve().parent)


SUPPORTED_ENTRY_FIELD_TYPES: tuple[object, ...] = (str, str | None, datetime, int)


def _entry_field_type(hint: object) -> object:
    plain = hint.__value__ if isinstance(hint, TypeAliasType) else hint
    parts = get_args(plain)
    if get_origin(plain) is tuple and parts and all(part is str for part in parts):
        return plain
    return plain if plain in SUPPORTED_ENTRY_FIELD_TYPES else None


def checked_entry_fields(entry_type: type) -> dict[str, object]:
    if not is_dataclass(entry_type):
        raise TypeError(f"{MODULE}: {entry_type.__name__}: entry type is not a dataclass")
    hints = get_type_hints(entry_type)
    checked: dict[str, object] = {}
    for name in (field.name for field in fields(entry_type)):
        field_type = _entry_field_type(hints[name])
        if field_type is None:
            raise TypeError(
                f"{MODULE}: {entry_type.__name__}.{name}: "
                "entry field must be str, str | None, datetime, int or a tuple of str"
            )
        checked[name] = field_type
    return checked


def encode_entry(entry: Any) -> dict[str, object]:
    encoded: dict[str, object] = {}
    for field in fields(entry):
        value = getattr(entry, field.name)
        if isinstance(value, datetime):
            encoded[field.name] = value.isoformat()
        else:
            encoded[field.name] = list(value) if isinstance(value, tuple) else value
    return encoded


def _decoded_field(name: str, field_type: object, value: object) -> object:
    if field_type is int:
        if type(value) is not int:
            raise ValueError(f"{MODULE}: entry field '{name}' is not an integer")
        return value
    if get_origin(field_type) is tuple:
        if (
            not isinstance(value, list)
            or len(value) != len(get_args(field_type))
            or not all(isinstance(part, str) for part in value)
        ):
            raise ValueError(
                f"{MODULE}: entry field '{name}' is not a list of "
                f"{len(get_args(field_type))} strings"
            )
        return tuple(value)
    if value is None and field_type == (str | None):
        return None
    if not isinstance(value, str):
        raise ValueError(f"{MODULE}: entry field '{name}' is not a string")
    return datetime.fromisoformat(value) if field_type is datetime else value


def decode_entry[E](entry_type: type[E], field_types: Mapping[str, object], raw: object) -> E:
    if not isinstance(raw, dict) or set(raw) != set(field_types):
        raise ValueError(f"{MODULE}: entry has unexpected fields")
    values = {
        name: _decoded_field(name, field_type, raw[name])
        for name, field_type in field_types.items()
    }
    return entry_type(**values)


class FileRecordingLedger[E](ChainLog):
    def __init__(
        self,
        path: Path | str,
        entry_type: type[E],
        anchor: HeadAnchor | None = None,
        *,
        require_anchor: bool = False,
    ) -> None:
        self._entry_type = entry_type
        self._field_types = checked_entry_fields(entry_type)
        self._entries: list[E] = []
        super().__init__(
            path,
            persistence_policy("ledger", CHAIN_FIELDS | {"entry"}),
            anchor=anchor,
            require_anchor=require_anchor,
        )

    def append(self, entry: E) -> None:
        with self._mutating:
            self._require_open()
            self._commit_record({"entry": encode_entry(entry)})
            self._entries.append(entry)

    def entries(self) -> tuple[E, ...]:
        return tuple(self._entries)

    def _apply_replayed(self, body: Mapping[str, Any]) -> None:
        self._entries.append(decode_entry(self._entry_type, self._field_types, body["entry"]))


class JsonRecordStore:
    def __init__(self, directory: Path | str) -> None:
        self._directory = Path(directory)
        make_owner_only_directory(self._directory)

    @property
    def directory(self) -> Path:
        return self._directory

    def put(self, key: str, value: Mapping[str, Any]) -> None:
        path = self._path_of(key)
        document = canonical_json(
            {
                "content_digest": digest_of_bytes(canonical_bytes(value)),
                "value": value,
            }
        )
        replace_file(path, document.encode("utf-8"), TEMPORARY_PREFIX)
        fsync_directory(self._directory)

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path_of(key)
        try:
            raw = read_owned(path)
        except FileNotFoundError:
            return None
        except NotOwnFile as refused:
            raise RecordCorrupt(
                f"{MODULE}: {key}: record file is not trusted: {refused}"
            ) from refused
        return self._decode(key, raw)

    def keys(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                path.name.removesuffix(RECORD_SUFFIX)
                for path in self._directory.iterdir()
                if path.name.endswith(RECORD_SUFFIX)
            )
        )

    def _path_of(self, key: str) -> Path:
        if not RECORD_KEY_PATTERN.fullmatch(key) or ".." in key:
            raise InvalidRecordKey(f"{MODULE}: {key!r}: key is not a safe record name")
        return self._directory / f"{key}{RECORD_SUFFIX}"

    def _decode(self, key: str, raw: bytes) -> dict[str, Any]:
        try:
            document = strict_json(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise RecordCorrupt(f"{MODULE}: {key}: record is not valid JSON") from None
        if not isinstance(document, dict) or set(document) != {"content_digest", "value"}:
            raise RecordCorrupt(f"{MODULE}: {key}: record has unexpected fields")
        value = document["value"]
        if not isinstance(value, dict):
            raise RecordCorrupt(f"{MODULE}: {key}: record value is not an object")
        if document["content_digest"] != digest_of_bytes(canonical_bytes(value)):
            raise RecordCorrupt(f"{MODULE}: {key}: content digest mismatch")
        return value


__all__ = [
    "AnchorCorrupt",
    "AnchorMismatch",
    "AnchorMissing",
    "AnchorRegression",
    "AnchorViolation",
    "FileEffectJournal",
    "FileHeadAnchor",
    "FileRecordingLedger",
    "InvalidRecordKey",
    "JournalClosed",
    "JournalCorrupt",
    "JournalLocked",
    "JsonRecordStore",
    "MonotonicCounter",
    "PersistenceError",
    "RecordCorrupt",
    "StoredAnchor",
    "TailTruncated",
    "TailUnauthenticated",
    "checked_entry_fields",
    "decode_entry",
    "decode_meta",
    "encode_entry",
    "encode_meta",
    "persistence_anchor_fault",
    "persistence_policy",
]
