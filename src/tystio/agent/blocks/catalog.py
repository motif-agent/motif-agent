import importlib
from collections.abc import Callable
from typing import Any

from tystio.agent.blocks.standard import SQL_PACKAGE as SQL_PACKAGE
from tystio.agent.blocks.standard import STANDARD_BLOCKS
from tystio.agent.blocks.standard import standard_names as standard_names
from tystio.agent.sdk.agents.nodes import node_spec_of

MODULE = "blocks/catalog.py"

SQL_DEPENDENCY = "sqlglot"
SQL_BLOCKS = tuple(name for _, module, name in STANDARD_BLOCKS if module == SQL_PACKAGE)


def _defined(role: str, module: str, name: str) -> Callable[..., Any]:
    block: Callable[..., Any] = getattr(importlib.import_module(module), name)
    if role_of(block) != role:
        raise ValueError(f"{MODULE}: {module}.{name}: is not the standard block '{role}'")
    return block


def sql_blocks() -> tuple[Callable[..., Any], ...]:
    try:
        module = importlib.import_module(SQL_PACKAGE)
    except ModuleNotFoundError as error:
        if error.name != SQL_DEPENDENCY:
            raise
        return ()
    return tuple(getattr(module, name) for name in SQL_BLOCKS)


def standard_blocks() -> tuple[Callable[..., Any], ...]:
    return (*CORE_BLOCKS, *sql_blocks())


def role_of(block: Callable[..., Any]) -> str:
    spec = node_spec_of(block)
    if spec is None or spec.role is None:
        raise ValueError(f"{MODULE}: block: {block!r} is not a standard block")
    return spec.role


# Why: the table in blocks/standard.py is the one list of standard blocks; reading names
# from it loads nothing, and only this catalog loads the blocks themselves.
CORE_BLOCKS: tuple[Callable[..., Any], ...] = tuple(
    _defined(role, module, name) for role, module, name in STANDARD_BLOCKS if module != SQL_PACKAGE
)
