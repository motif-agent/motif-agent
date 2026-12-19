import hmac
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from tystio.agent.ext.fileio import NotOwnFile, read_owned, replace_file
from tystio.agent.ext.storage.chainlog import GENESIS_HASH, HASH_PATTERN, Anchor, HeadAnchor
from tystio.agent.ext.storage.errors import AnchorCorrupt, AnchorRegression
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.kernel.digest import canonical_bytes, canonical_json, strict_json
from tystio.agent.kernel.signing import hmac_matches, hmac_tag
from tystio.agent.sdk.security.config import MIN_SIGNING_KEY_BYTES

MODULE = "ext/storage/anchor.py"

ANCHOR_FIELDS = frozenset({"sequence", "head_hash", "previous_mac", "mac"})
RECORD_AUTH_LABEL = "record-auth"
ANCHOR_TEMPORARY_PREFIX = ".tmp-anchor-"


class MonotonicCounter(Protocol):
    def current(self) -> int: ...

    def advance_to(self, value: int) -> None: ...


@dataclass(frozen=True)
class StoredAnchor:
    anchor: Anchor
    previous_mac: str
    mac: str

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "previous_mac", self.previous_mac)
        require_nonempty_text(MODULE, "mac", self.mac)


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
        # Why: the MAC cannot tell an older genuine anchor from the latest; only an external
        # counter catches the log and its anchor file rolled back together.
        if self._counter is not None and self._counter.current() > floor:
            raise AnchorRegression(
                f"{MODULE}: {self._path}: anchor sequence {floor} is behind the external "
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
        # Why: the counter moves after the file, so a crash in between leaves it behind the
        # file, which load accepts; the other order would refuse a genuine anchor.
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


__all__ = ["FileHeadAnchor", "HeadAnchor", "MonotonicCounter", "StoredAnchor"]
