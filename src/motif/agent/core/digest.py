import hashlib
import json
from dataclasses import dataclass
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
