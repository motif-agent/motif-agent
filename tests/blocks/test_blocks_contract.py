import importlib
import inspect
import pkgutil
from collections.abc import Callable
from typing import Any

import pytest

import motif.agent.blocks as blocks_package
from motif.agent.blocks import BlockInvalid, catalog
from motif.agent.blocks.names import PUBLIC_NAMES
from motif.agent.sdk import Context, NodeKind, SdkError, node_spec_of

SHARED_PACKAGES = {"assurance", "repository"}
# Packages that only re-export blocks under their public <subject>.<verb> names.
PUBLIC_PATHS = {name.split(".")[0] for name in PUBLIC_NAMES.values() if "." in name}
BLOCKS = catalog.standard_blocks()


def block_id(block: Callable[..., Any]) -> str:
    return getattr(block, "__name__", repr(block))


def block_packages() -> set[str]:
    return {
        info.name
        for info in pkgutil.iter_modules(blocks_package.__path__)
        if info.ispkg and info.name not in SHARED_PACKAGES | PUBLIC_PATHS
    }


def test_the_catalog_lists_every_block_package() -> None:
    listed = {block.__module__.split(".")[3] for block in BLOCKS}
    missing = block_packages() - listed
    if "sqlglot" not in {m.name for m in pkgutil.iter_modules()}:
        missing -= {"text_to_sql", "query_sql"}
    assert not missing, f"block packages missing from catalog.standard_blocks(): {missing}"


@pytest.mark.parametrize("block", BLOCKS, ids=block_id)
def test_a_block_is_a_described_coroutine_that_takes_the_context_first(
    block: Callable[..., Any],
) -> None:
    spec = node_spec_of(block)
    assert spec is not None and spec.kind is NodeKind.BLOCK
    assert spec.role and spec.description
    target = inspect.unwrap(block)
    assert inspect.iscoroutinefunction(target)
    parameters = list(inspect.signature(target).parameters.values())
    assert parameters[0].annotation in (Context, "Context")


def test_every_block_error_for_an_invalid_result_derives_from_block_invalid() -> None:
    offenders = []
    for info in pkgutil.walk_packages(blocks_package.__path__, "motif.agent.blocks."):
        try:
            module = importlib.import_module(info.name)
        except ModuleNotFoundError as error:
            if error.name == catalog.SQL_DEPENDENCY:
                continue
            raise
        for name, value in vars(module).items():
            if (
                isinstance(value, type)
                and value.__module__ == module.__name__
                and issubclass(value, SdkError)
                and not issubclass(value, BlockInvalid)
            ):
                offenders.append(f"{module.__name__}.{name}")
    assert not offenders, offenders
