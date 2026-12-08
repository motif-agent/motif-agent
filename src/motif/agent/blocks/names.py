import importlib
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

MODULE = "blocks/names.py"
BLOCKS_PACKAGE = "motif.agent.blocks"
PUBLIC_NAMES: Mapping[str, str] = MappingProxyType(
    {
        "answer": "answer",
        "calculate": "calculate",
        "chunk": "chunk",
        "clarify": "clarify",
        "classify": "classify",
        "batch.classify": "batch.classify",
        "tool.dispatch": "tool.dispatch",
        "extract": "extract",
        "generate": "generate",
        "guardrail": "guardrail",
        "entity.link": "entity.link",
        "pii.mask": "pii.mask",
        "ranking.merge": "ranking.merge",
        "normalize": "normalize",
        "context.pack": "context.pack",
        "document.parse": "document.parse",
        "sql.query": "sql.query",
        "reconcile": "reconcile",
        "template.render": "template.render",
        "rerank": "rerank",
        "date.resolve": "date.resolve",
        "retrieve": "retrieve",
        "route": "route",
        "output.generate": "output.generate",
        "sql.generate": "sql.generate",
        "state.track": "state.track",
    }
)
ROLES: Mapping[str, str] = MappingProxyType({name: role for role, name in PUBLIC_NAMES.items()})


def public_name(role: str) -> str:
    try:
        return PUBLIC_NAMES[role]
    except KeyError:
        raise KeyError(f"{MODULE}: role: {role!r} is not a standard block") from None


def block_role(name: str) -> str:
    if name in ROLES:
        return ROLES[name]
    if name in PUBLIC_NAMES:
        return name
    raise KeyError(f"{MODULE}: name: {name!r} is not a standard block")


def public_block(name: str) -> Callable[..., Any]:
    block_role(name)
    *module, attribute = name.split(".")
    target = ".".join([BLOCKS_PACKAGE, *(module or [attribute])])
    block: Callable[..., Any] = getattr(importlib.import_module(target), attribute)
    return block


__all__ = ["PUBLIC_NAMES", "ROLES", "block_role", "public_block", "public_name"]
