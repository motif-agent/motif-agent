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

SQL_DEPENDENCY = "sqlglot"
SQL_BLOCKS = (
    ("motif.agent.blocks.sql", "generate"),
    ("motif.agent.blocks.sql", "query"),
)
CORE_BLOCKS: tuple[Callable[..., Any], ...] = (
    answer,
    calculate,
    chunk,
    clarify,
    classify,
    batch.classify,
    tool.dispatch,
    extract,
    generate,
    guardrail,
    entity.link,
    pii.mask,
    ranking.merge,
    document.parse,
    normalize,
    context.pack,
    reconcile,
    template.render,
    dates.resolve,
    retrieve,
    rerank,
    route,
    output.generate,
    states.track,
)


def sql_blocks() -> tuple[Callable[..., Any], ...]:
    try:
        modules = [(importlib.import_module(module), name) for module, name in SQL_BLOCKS]
    except ModuleNotFoundError as error:
        if error.name != SQL_DEPENDENCY:
            raise
        return ()
    return tuple(getattr(module, name) for module, name in modules)


def standard_blocks() -> tuple[Callable[..., Any], ...]:
    return (*CORE_BLOCKS, *sql_blocks())
