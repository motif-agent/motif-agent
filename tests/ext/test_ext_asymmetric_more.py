import base64
import builtins
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1
from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key as ec_key
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from tystio.agent.ext.trust import asymmetric
from tystio.agent.ext.trust.asymmetric import (
    DOMAIN_PREFIX,
    ED25519_V1,
    AsymmetricUnavailable,
    Ed25519Signer,
    Ed25519Verifier,
    KeyRing,
    KeyRingError,
    KeyRingVerifier,
    generate_private_key,
    parse_tag,
    private_key_from_pem,
    private_key_from_raw,
    private_key_to_pem,
    private_key_to_raw,
    public_key_from_pem,
    public_key_from_raw,
    public_key_to_pem,
    public_key_to_raw,
    signed_message,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def test_raw_and_pem_round_trips_preserve_the_key() -> None:
    key = generate_private_key()
    raw = private_key_to_raw(key)
    assert len(raw) == 32
    assert private_key_to_raw(private_key_from_raw(raw)) == raw
    assert private_key_to_raw(private_key_from_pem(private_key_to_pem(key))) == raw
    public = key.public_key()
    public_raw = public_key_to_raw(public)
    assert len(public_raw) == 32
    assert public_key_to_raw(public_key_from_raw(public_raw)) == public_raw
    assert public_key_to_raw(public_key_from_pem(public_key_to_pem(public))) == public_raw


def test_pem_of_a_different_key_type_is_refused() -> None:
    other = ec_key(SECP256R1())
    private_pem = other.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    public_pem = other.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    with pytest.raises(ValueError, match="not an Ed25519 private key"):
        private_key_from_pem(private_pem)
    with pytest.raises(ValueError, match="not an Ed25519 public key"):
        public_key_from_pem(public_pem)


def test_missing_cryptography_raises_unavailable_with_install_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_import = builtins.__import__

    def blocked(name: str, *args: object, **kwargs: object) -> object:
        if name.startswith("cryptography"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(AsymmetricUnavailable, match=r"tystio-agent\[asymmetric\]"):
        asymmetric.generate_private_key()


def test_sign_produces_a_domain_separated_tag_that_verifies() -> None:
    key = generate_private_key()
    signer = Ed25519Signer("k1", key)
    assert signer.key_id == "k1"
    assert repr(signer) == "Ed25519Signer(key_id='k1')"
    tag = signer.sign(b"payload")
    algorithm, key_id, encoded = tag.split(":")
    assert (algorithm, key_id) == (ED25519_V1, "k1")
    message = DOMAIN_PREFIX + b"ed25519.v1\0k1\0payload"
    assert signed_message(ED25519_V1, "k1", b"payload") == message
    key.public_key().verify(base64.urlsafe_b64decode(encoded), message)
    verifier = Ed25519Verifier("k1", key.public_key())
    assert verifier.symmetric is False
    assert verifier.verify(b"payload", tag) is True


def test_verifier_rejects_tampering_wrong_key_and_wrong_key_id() -> None:
    key = generate_private_key()
    tag = Ed25519Signer("k1", key).sign(b"payload")
    assert Ed25519Verifier("k1", key.public_key()).verify(b"payloaD", tag) is False
    stranger = generate_private_key().public_key()
    assert Ed25519Verifier("k1", stranger).verify(b"payload", tag) is False
    assert Ed25519Verifier("k2", key.public_key()).verify(b"payload", tag) is False
    relabelled = tag.replace(":k1:", ":k2:")
    assert Ed25519Verifier("k2", key.public_key()).verify(b"payload", relabelled) is False


@pytest.mark.parametrize("key_id", ["", "a:b", "a\0b"])
def test_invalid_key_ids_are_refused(key_id: str) -> None:
    key = generate_private_key()
    with pytest.raises(ValueError, match="key_id"):
        Ed25519Signer(key_id, key)
    with pytest.raises(ValueError, match="key_id"):
        Ed25519Verifier(key_id, key.public_key())
    with pytest.raises(ValueError, match="key_id"):
        KeyRing().add(key_id, key.public_key(), T0)


def test_parse_tag_rejects_malformed_tags() -> None:
    good = Ed25519Signer("k", generate_private_key()).sign(b"x")
    parsed = parse_tag(good)
    assert parsed is not None
    assert (parsed.algorithm, parsed.key_id, len(parsed.signature)) == (ED25519_V1, "k", 64)
    encoded = good.split(":")[2]
    unpadded = encoded.rstrip("=")
    short = base64.urlsafe_b64encode(b"\0" * 63).decode()
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    last = alphabet[alphabet.index(encoded[85]) | 1]
    non_canonical = encoded[:85] + last + encoded[86:]
    assert base64.urlsafe_b64decode(non_canonical) == base64.urlsafe_b64decode(encoded)
    bad_tags: list[object] = [
        None,
        42,
        "",
        "a:b",
        "a:b:c:d",
        f"rsa.v1:k:{encoded}",
        f"{ED25519_V1}::{encoded}",
        f"{ED25519_V1}:k:{unpadded}",
        f"{ED25519_V1}:k:{short}",
        f"{ED25519_V1}:k:{non_canonical}",
        f"{ED25519_V1}:k:\u00e9\u00e9",
        f"{ED25519_V1}:k:A",
    ]
    for bad in bad_tags:
        assert parse_tag(bad) is None, bad
    assert Ed25519Verifier("k", generate_private_key().public_key()).verify(b"x", "junk") is False


def test_keyring_add_refuses_duplicates_and_inverted_windows() -> None:
    ring = KeyRing()
    public = generate_private_key().public_key()
    ring.add("k", public, T0)
    with pytest.raises(KeyRingError, match="already registered"):
        ring.add("k", public, T0)
    with pytest.raises(KeyRingError, match="not_after must be later"):
        ring.add("j", public, T0, T0)
    assert ring.key_ids() == frozenset({"k"})
    entry = ring.entry("k")
    assert entry is not None
    assert (entry.not_before, entry.not_after, entry.revoked) == (T0, None, False)
    assert ring.entry("missing") is None


def test_keyring_retire_and_revoke_rules() -> None:
    ring = KeyRing()
    ring.add("k", generate_private_key().public_key(), T0)
    with pytest.raises(KeyRingError, match="unknown key_id nope"):
        ring.retire("nope", T0 + timedelta(days=1))
    with pytest.raises(KeyRingError, match="unknown key_id nope"):
        ring.revoke("nope")
    with pytest.raises(KeyRingError, match="must follow not_before"):
        ring.retire("k", T0)
    ring.retire("k", T0 + timedelta(days=10))
    with pytest.raises(KeyRingError, match="cannot be extended"):
        ring.retire("k", T0 + timedelta(days=11))
    ring.retire("k", T0 + timedelta(days=5))
    entry = ring.entry("k")
    assert entry is not None and entry.not_after == T0 + timedelta(days=5)
    ring.revoke("k")
    entry = ring.entry("k")
    assert entry is not None and entry.revoked is True


def test_keyring_verifier_honours_validity_window_and_revocation() -> None:
    key = generate_private_key()
    ring = KeyRing()
    ring.add("k", key.public_key(), T0, T0 + timedelta(days=2))
    clock = FixedClock(T0)
    verifier = KeyRingVerifier(ring, clock)
    assert verifier.symmetric is False
    tag = Ed25519Signer("k", key).sign(b"body")
    assert verifier.verify(b"body", tag) is True
    assert verifier.verify(b"other", tag) is False
    clock.now = T0 - timedelta(seconds=1)
    assert verifier.verify(b"body", tag) is False
    clock.now = T0 + timedelta(days=2)
    assert verifier.verify(b"body", tag) is False
    clock.now = T0 + timedelta(days=1)
    assert verifier.verify(b"body", tag) is True
    ring.revoke("k")
    assert verifier.verify(b"body", tag) is False


def test_keyring_verifier_unknown_key_algorithm_filter_and_clock_failure() -> None:
    key = generate_private_key()
    ring = KeyRing()
    ring.add("k", key.public_key(), T0)
    tag = Ed25519Signer("k", key).sign(b"body")
    no_algorithms = KeyRingVerifier(ring, FixedClock(T0), accepted_algorithms=())
    assert no_algorithms.verify(b"body", tag) is False
    unknown = Ed25519Signer("other", key).sign(b"body")
    assert KeyRingVerifier(ring, FixedClock(T0)).verify(b"body", unknown) is False

    def broken_clock() -> datetime:
        raise RuntimeError("clock down")

    assert KeyRingVerifier(ring, broken_clock).verify(b"body", tag) is False
