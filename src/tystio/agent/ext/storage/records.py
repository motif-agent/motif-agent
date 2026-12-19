import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tystio.agent.ext.fileio import NotOwnFile, make_owner_only_directory, read_owned, replace_file
from tystio.agent.ext.storage.errors import PersistenceError
from tystio.agent.kernel.digest import canonical_bytes, canonical_json, digest_of_bytes, strict_json

MODULE = "ext/storage/records.py"

RECORD_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
RECORD_SUFFIX = ".json"
TEMPORARY_PREFIX = ".tmp-"


class RecordCorrupt(PersistenceError): ...


def _is_record_key(key: str) -> bool:
    return RECORD_KEY_PATTERN.fullmatch(key) is not None and ".." not in key


class InvalidRecordKey(PersistenceError): ...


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
        """The keys of stored records; a file whose name no key could have is not one of them."""
        names = (
            path.name.removesuffix(RECORD_SUFFIX)
            for path in self._directory.iterdir()
            if path.name.endswith(RECORD_SUFFIX)
        )
        return tuple(sorted(name for name in names if _is_record_key(name)))

    def _path_of(self, key: str) -> Path:
        if not _is_record_key(key):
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


__all__ = ["InvalidRecordKey", "JsonRecordStore", "RecordCorrupt"]
