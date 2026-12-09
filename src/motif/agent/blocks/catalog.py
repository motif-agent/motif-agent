import importlib
from collections.abc import Callable
from typing import Any

from motif.agent.blocks import (
    batch,
    context,
    document,
    entity,
    output,
    pii,
    ranking,
    template,
    tool,
)
from motif.agent.blocks import date as dates
from motif.agent.blocks import state as states
from motif.agent.blocks.answer import answer
from motif.agent.blocks.calculate import calculate
from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.clarify import clarify
from motif.agent.blocks.classify import classify
from motif.agent.blocks.extract import extract
from motif.agent.blocks.generate import generate
from motif.agent.blocks.guardrail import guardrail
from motif.agent.blocks.normalize import normalize
from motif.agent.blocks.reconcile import reconcile
from motif.agent.blocks.rerank import rerank
from motif.agent.blocks.retrieve import retrieve
from motif.agent.blocks.route import route
from motif.agent.sdk.agents.nodes import node_spec_of

MODULE = "blocks/catalog.py"

SQL_DEPENDENCY = "sqlglot"
SQL_PACKAGE = "motif.agent.blocks.sql"
SQL_BLOCKS = ("generate", "query")
CORE_BLOCKS: tuple[Callable[..., Any], ...] = (
    answer,
    batch.classify,
    calculate,
    chunk,
    clarify,
    classify,
    context.pack,
    dates.resolve,
    document.parse,
    entity.link,
    extract,
    generate,
    guardrail,
    normalize,
    output.generate,
    pii.mask,
    ranking.merge,
    reconcile,
    rerank,
    retrieve,
    route,
    states.track,
    template.render,
    tool.dispatch,
)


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


def standard_names() -> tuple[str, ...]:
    """Every standard block's role, the SQL blocks included even without sqlglot."""
    subject = SQL_PACKAGE.rsplit(".", 1)[1]
    return (*map(role_of, CORE_BLOCKS), *(f"{subject}.{name}" for name in SQL_BLOCKS))
