import re

from motif.agent.sdk.errors import SdkError

MODULE = "sdk/naming.py"
SEPARATOR = "."
WIRE_SEPARATOR = "_"
PART = re.compile(r"^[a-z][a-z0-9]*$")
VERBS = frozenset(
    {
        "aggregate",
        "answer",
        "calculate",
        "chunk",
        "clarify",
        "classify",
        "compare",
        "compose",
        "convert",
        "decode",
        "decompose",
        "decrypt",
        "detect",
        "dispatch",
        "encode",
        "encrypt",
        "evaluate",
        "extract",
        "fetch",
        "fill",
        "filter",
        "format",
        "generate",
        "hash",
        "link",
        "mask",
        "match",
        "merge",
        "normalize",
        "pack",
        "parse",
        "query",
        "rank",
        "reconcile",
        "redact",
        "render",
        "rerank",
        "resolve",
        "retrieve",
        "route",
        "search",
        "sign",
        "sort",
        "tokenize",
        "track",
        "transform",
        "validate",
        "verify",
    }
)


def require_part(part: object, what: str = "name") -> str:
    if not isinstance(part, str) or not PART.fullmatch(part):
        raise SdkError(
            f"{MODULE}: {what}: {part!r} must be lowercase letters and digits, "
            "starting with a letter, with no underscores"
        )
    return part


def require_verb(verb: object) -> str:
    action = require_part(verb, "action")
    if action not in VERBS:
        raise SdkError(f"{MODULE}: action: {action!r} is not an approved verb")
    return action


def split_name(name: object) -> tuple[str, ...]:
    if not isinstance(name, str) or not name:
        raise SdkError(f"{MODULE}: name: {name!r} must be non-empty text")
    return tuple(require_part(part) for part in name.split(SEPARATOR))


def join_name(*parts: str) -> str:
    if not parts:
        raise SdkError(f"{MODULE}: name: give at least one part")
    return SEPARATOR.join(require_part(part) for part in parts)


def encode_name(name: str) -> str:
    return WIRE_SEPARATOR.join(split_name(name))


def decode_name(wire: str) -> str:
    if not isinstance(wire, str) or not wire:
        raise SdkError(f"{MODULE}: wire name: {wire!r} must be non-empty text")
    return join_name(*wire.split(WIRE_SEPARATOR))


__all__ = [
    "VERBS",
    "decode_name",
    "encode_name",
    "join_name",
    "require_part",
    "require_verb",
    "split_name",
]
