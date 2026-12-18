import hmac
from collections.abc import Callable
from typing import Protocol

from motif.agent.kernel.checks import declared_callable, declared_member

MODULE = "kernel/signing.py"


class Signer(Protocol):
    def sign(self, payload: bytes) -> str: ...


class SignatureVerifier(Protocol):
    """Optional: symmetric = False for a public key; key_state(tag) names what decides the key."""

    def verify(self, payload: bytes, tag: str) -> bool: ...


FIXED_KEY_STATE = "fixed_key"


class HmacVerifier:
    symmetric = True

    def __init__(self, key: bytes) -> None:
        self._key = key

    def key_state(self, tag: str) -> object:
        return FIXED_KEY_STATE

    def verify(self, payload: bytes, tag: str) -> bool:
        return hmac_matches(self._key, payload, tag)


def hmac_tag(key: bytes, payload: bytes) -> str:
    return hmac.new(key, payload, "sha256").hexdigest()


def hmac_matches(key: bytes, payload: bytes, tag: str) -> bool:
    return hmac.compare_digest(hmac_tag(key, payload), tag)


def is_symmetric(verifier: object) -> bool:
    """False only when the verifier declares ``symmetric = False``."""
    return (
        declared_member(MODULE, verifier, "symmetric", kind=bool, need="True or False") is not False
    )


def key_state_of(verifier: object, tag: str) -> object | None:
    """What decides whether the verifier still accepts the key of ``tag``; None forbids caching."""
    declared = declared_callable(MODULE, verifier, "key_state")
    if declared is None:
        return None
    try:
        state: object = declared(tag)
    except Exception:  # noqa: BLE001 -- a verifier that cannot state its key state is never cached
        return None
    return state


def signature_holds(verifier: SignatureVerifier, payload: bytes, tag: str) -> bool:
    try:
        return verifier.verify(payload, tag) is True
    except Exception:  # noqa: BLE001 -- any verification error means the signature does not hold
        return False


def payload_signature_holds(
    verifier: SignatureVerifier, payload: Callable[[], bytes], tag: str
) -> bool:
    try:
        content = payload()
    except (AttributeError, TypeError, ValueError, RecursionError, OverflowError):
        return False
    return signature_holds(verifier, content, tag)


__all__ = [
    "FIXED_KEY_STATE",
    "HmacVerifier",
    "SignatureVerifier",
    "Signer",
    "hmac_matches",
    "hmac_tag",
    "is_symmetric",
    "key_state_of",
    "payload_signature_holds",
    "signature_holds",
]
