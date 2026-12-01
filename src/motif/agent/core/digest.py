import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


class UnverifiableValue(TypeError): ...


def digest_of_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@dataclass(frozen=True)
class Snapshot:
    content: bytes
    digest: str

    def __post_init__(self) -> None:
        if digest_of_bytes(self.content) != self.digest:
            raise UnverifiableValue("core/digest.py: snapshot: digest does not match content")

    @property
    def value(self) -> Any:
        return json.loads(self.content)


def _has_only_string_keys(value: Any) -> bool:
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _has_only_string_keys(item) for key, item in value.items()
        )
    if isinstance(value, list | tuple):
        return all(_has_only_string_keys(item) for item in value)
    return True


def _require_string_keys(value: Any, path: str) -> None:
    if _has_only_string_keys(value):
        return
    _locate_non_string_key(value, path)


def _locate_non_string_key(value: Any, path: str) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise UnverifiableValue(
                    f"core/digest.py: {path}: dict keys must be str, got {type(key).__name__}"
                )
            _locate_non_string_key(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            _locate_non_string_key(item, f"{path}[{index}]")


def _exact_float(literal: str) -> float:
    number = float(literal)
    try:
        exact = Decimal(literal) == Decimal(repr(number))
    except InvalidOperation:
        exact = False
    if not exact:
        digits = sum(character.isdigit() for character in literal.split("e")[0].split("E")[0])
        raise UnverifiableValue(
            f"core/digest.py: json_value_of: a number literal with {digits} digits cannot be "
            "held exactly as a float, so decoding it would silently change the value; send "
            "the amount as a string (for example a Decimal rendered with str) instead"
        )
    return number


def json_value_of(content: bytes | str) -> Any:
    """Decode JSON like ``json.loads`` but refuse numbers that a float would change.

    A number literal is accepted when the float it becomes prints back as the same decimal
    value (``0.1``, ``1.10`` and ``1e5`` pass); ``12345678901234567.89`` or ``1e400`` raise
    ``UnverifiableValue`` instead of losing precision. Integers are exact. Invalid JSON
    raises ``ValueError`` as before. The message never contains the literal itself.
    """
    return json.loads(content, parse_float=_exact_float)


def canonical_json(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def snapshot_of(value: Any) -> Snapshot:
    _require_string_keys(value, "value")
    try:
        content = canonical_json(value).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise UnverifiableValue(f"core/digest.py: value: {error}") from error
    snapshot = object.__new__(Snapshot)
    object.__setattr__(snapshot, "content", content)
    object.__setattr__(snapshot, "digest", digest_of_bytes(content))
    return snapshot
