import hmac
from collections.abc import Callable
from typing import Protocol, runtime_checkable


class Signer(Protocol):
    def sign(self, payload: bytes) -> str: ...


class SignatureVerifier(Protocol):
    def verify(self, payload: bytes, tag: str) -> bool: ...


@runtime_checkable
class VerifierSymmetry(Protocol):
    """A verifier that says whether its key also signs; undeclared counts as symmetric."""

    @property
    def symmetric(self) -> bool: ...


@runtime_checkable
class VerifierKeyState(Protocol):
    """A verifier that names what decides whether it still accepts the key of a tag."""

    def key_state(self, tag: str) -> object: ...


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
    return not (isinstance(verifier, VerifierSymmetry) and verifier.symmetric is False)


def key_state_of(verifier: object, tag: str) -> object | None:
    """What decides whether the verifier still accepts the key of ``tag``; None forbids caching."""
    if not isinstance(verifier, VerifierKeyState):
        return None
    declared: object = verifier.key_state
    if not callable(declared):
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
    "VerifierKeyState",
    "VerifierSymmetry",
    "hmac_matches",
    "hmac_tag",
    "is_symmetric",
    "key_state_of",
    "payload_signature_holds",
    "signature_holds",
]
