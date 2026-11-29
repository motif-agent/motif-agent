import hmac
from collections.abc import Callable, Mapping
from typing import Protocol

from motif.agent.core.digest import canonical_json


class Signer(Protocol):
    def sign(self, payload: bytes) -> str: ...


class SignatureVerifier(Protocol):
    def verify(self, payload: bytes, tag: str) -> bool: ...


class HmacVerifier:
    symmetric = True

    def __init__(self, key: bytes) -> None:
        self._key = key

    def verify(self, payload: bytes, tag: str) -> bool:
        expected = hmac.new(self._key, payload, "sha256").hexdigest()
        return hmac.compare_digest(expected, tag)


def is_symmetric(verifier: object) -> bool:
    return getattr(verifier, "symmetric", True) is not False


def canonical_bytes(fields: Mapping[str, object]) -> bytes:
    return canonical_json(fields).encode("utf-8")


def signature_holds(verifier: SignatureVerifier, payload: bytes, tag: str) -> bool:
    try:
        return verifier.verify(payload, tag) is True
    except Exception:  # noqa: BLE001
        return False


def payload_signature_holds(
    verifier: SignatureVerifier, payload: Callable[[], bytes], tag: str
) -> bool:
    try:
        content = payload()
    except (AttributeError, TypeError, ValueError, RecursionError, OverflowError):
        return False
    return signature_holds(verifier, content, tag)
