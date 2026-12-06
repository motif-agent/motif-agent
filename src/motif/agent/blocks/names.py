import importlib
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

MODULE = "blocks/names.py"
BLOCKS_PACKAGE = "motif.agent.blocks"
# role (recorded in audit events and manifests) -> public import name. Roles stay as they are
# so earlier records keep their meaning; the public name is where the block is imported from.
PUBLIC_NAMES: Mapping[str, str] = MappingProxyType(
    {
        "answer": "answer",
        "calculate": "calculate",
        "chunk": "chunk",
        "clarify": "clarify",
        "classify": "classify",
        "classify_batch": "batch.classify",
        "dispatch_tool": "tool.dispatch",
        "extract": "extract",
        "generate": "generate",
        "guardrail": "guardrail",
        "link_entity": "entity.link",
        "mask_pii": "pii.mask",
        "merge_ranked": "ranking.merge",
        "normalize": "normalize",
        "pack_context": "context.pack",
        "parse_document": "document.parse",
        "query_sql": "sql.query",
        "reconcile": "reconcile",
        "render_template": "template.render",
        "rerank": "rerank",
        "resolve_date": "date.resolve",
        "retrieve": "retrieve",
        "route": "route",
        "structured_output": "output.generate",
        "text_to_sql": "sql.generate",
        "track_state": "state.track",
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
    """Import a standard block by its public name, such as ``pii.mask`` or ``classify``."""
    block_role(name)
    *module, attribute = name.split(".")
    target = ".".join([BLOCKS_PACKAGE, *(module or [attribute])])
    block: Callable[..., Any] = getattr(importlib.import_module(target), attribute)
    return block


__all__ = ["PUBLIC_NAMES", "ROLES", "block_role", "public_block", "public_name"]
