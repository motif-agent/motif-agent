import importlib
from collections.abc import Callable
from typing import Any

from motif.agent.blocks.answer import answer
from motif.agent.blocks.calculate import calculate
from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.clarify import clarify
from motif.agent.blocks.classify import classify, classify_batch
from motif.agent.blocks.dispatch_tool import dispatch_tool
from motif.agent.blocks.extract import extract
from motif.agent.blocks.generate import generate
from motif.agent.blocks.guardrail import guardrail
from motif.agent.blocks.link_entity import link_entity
from motif.agent.blocks.mask_pii import mask_pii
from motif.agent.blocks.merge_ranked import merge_ranked
from motif.agent.blocks.normalize import normalize
from motif.agent.blocks.pack_context import pack_context
from motif.agent.blocks.parse_document import parse_document
from motif.agent.blocks.reconcile import reconcile
from motif.agent.blocks.render_template import render_template
from motif.agent.blocks.rerank import rerank
from motif.agent.blocks.resolve_date import resolve_date
from motif.agent.blocks.retrieve import retrieve
from motif.agent.blocks.route import route
from motif.agent.blocks.structured_output import structured_output
from motif.agent.blocks.track_state import track_state

SQL_DEPENDENCY = "sqlglot"
SQL_BLOCKS = (
    ("motif.agent.blocks.text_to_sql", "text_to_sql"),
    ("motif.agent.blocks.query_sql", "query_sql"),
)
CORE_BLOCKS: tuple[Callable[..., Any], ...] = (
    answer,
    calculate,
    chunk,
    clarify,
    classify,
    classify_batch,
    dispatch_tool,
    extract,
    generate,
    guardrail,
    link_entity,
    mask_pii,
    merge_ranked,
    parse_document,
    normalize,
    pack_context,
    reconcile,
    render_template,
    resolve_date,
    retrieve,
    rerank,
    route,
    structured_output,
    track_state,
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
