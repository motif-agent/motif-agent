import importlib
import subprocess
import sys
from collections.abc import Callable
from typing import Any

import pytest

from motif.agent.blocks import catalog
from motif.agent.sdk.naming import split_name

BLOCKS_PACKAGE = "motif.agent.blocks"


def role_id(block: Callable[..., Any]) -> str:
    return catalog.role_of(block)


@pytest.mark.parametrize("block", catalog.standard_blocks(), ids=role_id)
def test_a_block_role_is_its_import_path_and_function_name(block: Callable[..., Any]) -> None:
    role = catalog.role_of(block)
    *subject, verb = split_name(role)
    package = importlib.import_module(".".join([BLOCKS_PACKAGE, *(subject or [verb])]))
    assert getattr(package, verb) is block
    assert block.__name__ == verb
    assert block.__module__.startswith(package.__name__ + ".")


def test_the_standard_names_list_every_block_role() -> None:
    names = catalog.standard_names()
    assert len(set(names)) == len(names)
    assert {catalog.role_of(block) for block in catalog.standard_blocks()} <= set(names)
    assert {"pii.mask", "date.resolve", "sql.generate", "sql.query", "classify"} <= set(names)


def test_a_function_that_is_not_a_block_has_no_role() -> None:
    with pytest.raises(ValueError, match=r"^blocks/catalog.py: block: .* is not a standard block"):
        catalog.role_of(len)


def test_a_table_entry_that_names_another_block_is_refused() -> None:
    with pytest.raises(ValueError, match="is not the standard block 'chunk'"):
        catalog._defined("chunk", "motif.agent.blocks.answer", "answer")


def test_reading_the_standard_names_loads_no_block() -> None:
    script = (
        "import sys\n"
        "import motif.agent.app.pack\n"
        "from motif.agent.blocks.standard import standard_names\n"
        "assert 'pii.mask' in standard_names()\n"
        "print(sorted(m for m in sys.modules if m.startswith('motif.agent.blocks')))\n"
    )
    printed = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    ).stdout
    assert printed.strip() == str(
        ["motif.agent.blocks", "motif.agent.blocks.common", "motif.agent.blocks.standard"]
    )
