import base64
import threading
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING

from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import FIXED_KEY_STATE
from motif.agent.sdk.errors import install_hint

MODULE = "ext/trust/asymmetric.py"

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )

ED25519_V1 = "ed25519.v1"
KNOWN_ALGORITHMS = frozenset({ED25519_V1})
TAG_SEPARATOR = ":"
DOMAIN_PREFIX = b"agent-sig-v1\0"
ED25519_SIGNATURE_BYTES = 64
INSTALL_HINT = install_hint("asymmetric")


class AsymmetricUnavailable(Exception):
    def __init__(self) -> None:
        super().__init__(f"{MODULE}: cryptography: package is not installed; {INSTALL_HINT}")


class KeyRingError(Exception): ...


def _require_cryptography() -> None:
    try:
        import cryptography.hazmat.primitives.asymmetric.ed25519
        import cryptography.hazmat.primitives.serialization  # noqa: F401 -- imported only to prove the extra is installed
    except ImportError as error:
        raise AsymmetricUnavailable() from error


def generate_private_key() -> "Ed25519PrivateKey":
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.generate()


def private_key_to_raw(private_key: "Ed25519PrivateKey") -> bytes:
    _require_cryptography()
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
    )

    return private_key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())


def private_key_from_raw(raw: bytes) -> "Ed25519PrivateKey":
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.from_private_bytes(raw)


def private_key_to_pem(private_key: "Ed25519PrivateKey") -> bytes:
    _require_cryptography()
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
    )

    return private_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


def private_key_from_pem(pem: bytes) -> "Ed25519PrivateKey":
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    loaded = load_pem_private_key(pem, password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise ValueError(f"{MODULE}: pem: not an Ed25519 private key")
    return loaded


def public_key_to_raw(public_key: "Ed25519PublicKey") -> bytes:
    _require_cryptography()
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)


def public_key_from_raw(raw: bytes) -> "Ed25519PublicKey":
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    return Ed25519PublicKey.from_public_bytes(raw)


def public_key_to_pem(public_key: "Ed25519PublicKey") -> bytes:
    _require_cryptography()
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return public_key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)


def public_key_from_pem(pem: bytes) -> "Ed25519PublicKey":
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    loaded = load_pem_public_key(pem)
    if not isinstance(loaded, Ed25519PublicKey):
        raise ValueError(f"{MODULE}: pem: not an Ed25519 public key")
    return loaded


def _check_key_id(key_id: str) -> None:
    if not key_id or TAG_SEPARATOR in key_id or "\0" in key_id:
        raise ValueError(f"{MODULE}: key_id: must be non-empty without ':' or NUL")


def signed_message(algorithm: str, key_id: str, payload: bytes) -> bytes:
    return (
        DOMAIN_PREFIX + algorithm.encode("utf-8") + b"\0" + key_id.encode("utf-8") + b"\0" + payload
    )


def _encode_signature(signature: bytes) -> str:
    return base64.urlsafe_b64encode(signature).decode("ascii")


def _decode_signature(text: str) -> bytes | None:
    try:
        signature = base64.urlsafe_b64decode(text.encode("ascii"))
    except ValueError:
        return None
    if _encode_signature(signature) != text:
        return None
    return signature


@dataclass(frozen=True)
class ParsedTag:
    algorithm: str
    key_id: str
    signature: bytes


def parse_tag(tag: object) -> ParsedTag | None:
    if not isinstance(tag, str) or not tag:
        return None
    parts = tag.split(TAG_SEPARATOR)
    if len(parts) != 3:
        return None
    algorithm, key_id, encoded = parts
    if algorithm not in KNOWN_ALGORITHMS or not key_id:
        return None
    signature = _decode_signature(encoded)
    if signature is None or len(signature) != ED25519_SIGNATURE_BYTES:
        return None
    return ParsedTag(algorithm, key_id, signature)


def _signature_holds(public_key: "Ed25519PublicKey", parsed: ParsedTag, payload: bytes) -> bool:
    try:
        message = signed_message(parsed.algorithm, parsed.key_id, payload)
        public_key.verify(parsed.signature, message)
    except Exception:  # noqa: BLE001 -- any verification error means the signature does not hold
        return False
    return True


class Ed25519Signer:
    def __init__(self, key_id: str, private_key: "Ed25519PrivateKey") -> None:
        _check_key_id(key_id)
        self._key_id = key_id
        self._private_key = private_key

    @property
    def key_id(self) -> str:
        return self._key_id

    def sign(self, payload: bytes) -> str:
        signature = self._private_key.sign(signed_message(ED25519_V1, self._key_id, payload))
        return TAG_SEPARATOR.join((ED25519_V1, self._key_id, _encode_signature(signature)))

    def __repr__(self) -> str:
        return f"Ed25519Signer(key_id={self._key_id!r})"


class Ed25519Verifier:
    symmetric = False

    def __init__(self, key_id: str, public_key: "Ed25519PublicKey") -> None:
        _check_key_id(key_id)
        self._key_id = key_id
        self._public_key = public_key

    def key_state(self, tag: str) -> object:
        return FIXED_KEY_STATE

    def verify(self, payload: bytes, tag: str) -> bool:
        parsed = parse_tag(tag)
        if parsed is None or parsed.algorithm != ED25519_V1 or parsed.key_id != self._key_id:
            return False
        return _signature_holds(self._public_key, parsed, payload)


@dataclass(frozen=True)
class KeyEntry:
    key_id: str
    public_key: "Ed25519PublicKey"
    not_before: datetime
    not_after: datetime | None = None
    revoked: bool = False


class KeyRing:
    def __init__(self) -> None:
        self._entries: dict[str, KeyEntry] = {}
        self._lock = threading.Lock()

    def add(
        self,
        key_id: str,
        public_key: "Ed25519PublicKey",
        not_before: datetime,
        not_after: datetime | None = None,
    ) -> None:
        _check_key_id(key_id)
        if not_after is not None and not_after <= not_before:
            raise KeyRingError(f"{MODULE}: keyring: not_after must be later than not_before")
        with self._lock:
            if key_id in self._entries:
                raise KeyRingError(f"{MODULE}: keyring: key_id {key_id} is already registered")
            self._entries[key_id] = KeyEntry(key_id, public_key, not_before, not_after)

    def retire(self, key_id: str, not_after: datetime) -> None:
        with self._lock:
            entry = self._require(key_id)
            if not_after <= entry.not_before:
                raise KeyRingError(f"{MODULE}: keyring: not_after must follow not_before")
            if entry.not_after is not None and not_after > entry.not_after:
                raise KeyRingError(f"{MODULE}: keyring: retirement cannot be extended")
            self._entries[key_id] = replace(entry, not_after=not_after)

    def revoke(self, key_id: str) -> None:
        with self._lock:
            self._entries[key_id] = replace(self._require(key_id), revoked=True)

    def entry(self, key_id: str) -> KeyEntry | None:
        with self._lock:
            return self._entries.get(key_id)

    def key_ids(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._entries)

    def _require(self, key_id: str) -> KeyEntry:
        entry = self._entries.get(key_id)
        if entry is None:
            raise KeyRingError(f"{MODULE}: keyring: unknown key_id {key_id}")
        return entry


class KeyRingVerifier:
    symmetric = False

    def __init__(
        self,
        keyring: KeyRing,
        clock: Clock,
        accepted_algorithms: Iterable[str] = frozenset({ED25519_V1}),
    ) -> None:
        self._keyring = keyring
        self._clock = clock
        self._accepted_algorithms = frozenset(accepted_algorithms)

    def verify(self, payload: bytes, tag: str) -> bool:
        try:
            return self._verify(payload, tag)
        except Exception:  # noqa: BLE001 -- any verification error means the signature does not hold
            return False

    def key_state(self, tag: str) -> object:
        """What acceptance of the key behind the tag rests on now; None when no key is known."""
        parsed = parse_tag(tag)
        if parsed is None or parsed.algorithm not in self._accepted_algorithms:
            return None
        entry = self._keyring.entry(parsed.key_id)
        if entry is None:
            return None
        return (entry.key_id, entry.revoked, _in_validity_window(entry, self._clock()))

    def _verify(self, payload: bytes, tag: str) -> bool:
        parsed = parse_tag(tag)
        if parsed is None or parsed.algorithm not in self._accepted_algorithms:
            return False
        entry = self._keyring.entry(parsed.key_id)
        if entry is None or entry.revoked:
            return False
        if not _in_validity_window(entry, self._clock()):
            return False
        return _signature_holds(entry.public_key, parsed, payload)


def _in_validity_window(entry: KeyEntry, now: datetime) -> bool:
    if now < entry.not_before:
        return False
    return entry.not_after is None or now < entry.not_after


__all__ = [
    "DOMAIN_PREFIX",
    "ED25519_V1",
    "AsymmetricUnavailable",
    "Ed25519Signer",
    "Ed25519Verifier",
    "KeyEntry",
    "KeyRing",
    "KeyRingError",
    "KeyRingVerifier",
    "ParsedTag",
    "generate_private_key",
    "parse_tag",
    "private_key_from_pem",
    "private_key_from_raw",
    "private_key_to_pem",
    "private_key_to_raw",
    "public_key_from_pem",
    "public_key_from_raw",
    "public_key_to_pem",
    "public_key_to_raw",
    "signed_message",
]
