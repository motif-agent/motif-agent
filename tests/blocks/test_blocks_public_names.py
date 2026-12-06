import pytest

from motif.agent.blocks import names
from motif.agent.blocks.catalog import standard_blocks
from motif.agent.blocks.names import (
    PUBLIC_NAMES,
    block_role,
    public_block,
    public_name,
)
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.naming import split_name


def role_of(block: object) -> str:
    spec = node_spec_of(block)
    assert spec is not None and spec.role is not None
    return spec.role


def test_every_standard_block_has_a_public_name() -> None:
    roles = {role_of(block) for block in standard_blocks()}
    assert roles <= set(PUBLIC_NAMES)


@pytest.mark.parametrize("role", sorted(PUBLIC_NAMES))
def test_a_public_name_imports_the_block_that_keeps_its_role(role: str) -> None:
    name = public_name(role)
    split_name(name)
    if name.startswith("sql."):
        pytest.importorskip("sqlglot")
    block = public_block(name)
    assert role_of(block) == role
    assert block_role(name) == role
    assert block_role(role) == role


def test_the_new_import_paths_read_as_subject_and_verb() -> None:
    from motif.agent.blocks import batch, document, output, pii
    from motif.agent.blocks.classify import classify_batch
    from motif.agent.blocks.mask_pii import mask_pii
    from motif.agent.blocks.parse_document import parse_document
    from motif.agent.blocks.structured_output import structured_output

    assert pii.mask is mask_pii
    assert document.parse is parse_document
    assert output.generate is structured_output
    assert batch.classify is classify_batch


def test_an_unknown_name_is_refused() -> None:
    with pytest.raises(KeyError, match=r"blocks/names.py: name: 'pii.redact'"):
        block_role("pii.redact")
    with pytest.raises(KeyError, match=r"blocks/names.py: role: 'grounded_rag'"):
        public_name("grounded_rag")
    assert names.ROLES["sql.generate"] == "text_to_sql"
