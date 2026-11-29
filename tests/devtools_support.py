"""Helpers shared by the devtools tests: throwaway application modules on sys.path."""

import importlib
import itertools
import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

_SEQUENCE = itertools.count()


class ModuleWriter:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.names: list[str] = []

    def write(self, source: str, stem: str = "app") -> str:
        name = f"devtools_{stem}_{next(_SEQUENCE)}"
        path = self.directory / f"{name}.py"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        importlib.invalidate_caches()
        self.names.append(name)
        return name

    def load(self, source: str, stem: str = "app") -> ModuleType:
        return importlib.import_module(self.write(source, stem))

    def forget(self) -> None:
        for name in self.names:
            sys.modules.pop(name, None)


def module_writer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    monkeypatch.syspath_prepend(str(tmp_path))
    writer = ModuleWriter(tmp_path)
    yield writer
    writer.forget()


CHAT_APP = """
import os
from typing import Any

from motif.agent.devtools import AgentApp
from motif.agent.ext.audit_jsonl import JsonlAuditSink
from motif.agent.sdk import (
    MODEL_ACTION,
    AssuranceRegistry,
    Context,
    OperationKind,
    PolicyLayer,
    ReleaseResult,
    Runtime,
    SecurityConfig,
    agent,
    block,
    json_adapter,
)

MODEL = "chat-model"
ROUTE = (OperationKind.MODEL_CALL, MODEL, MODEL_ACTION)


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


@block(role="draft a reply")
async def draft(ctx: Context, message: str) -> dict[str, Any]:
    reply = await ctx.invoke(OperationKind.MODEL_CALL, MODEL, MODEL_ACTION, {"message": message})
    return {"answer": reply["text"]}


@agent(description="greets the caller")
async def chat(ctx: Context, message: str) -> ReleaseResult:
    answer = await draft(ctx, message)
    return await ctx.release(answer)


@agent
async def plain(ctx: Context, n: int) -> dict[str, Any]:
    return {"n": n, "doubled": n * 2}


@agent
async def explode(ctx: Context) -> None:
    raise ValueError("kaboom")


def build() -> AgentApp:
    runtime = Runtime.development(models={MODEL: echo_model})
    return AgentApp(runtime=runtime, agents=[chat, plain, explode], version="v1")


def audited() -> AgentApp:
    audit = os.environ["DEVTOOLS_AUDIT"]
    runtime = Runtime.local(
        registry=AssuranceRegistry(),
        verifiers=[],
        policy_layers=[PolicyLayer("development")],
        security=SecurityConfig.development(),
        adapters={ROUTE: json_adapter(echo_model)},
        audit=JsonlAuditSink(audit),
    )
    return AgentApp(runtime=runtime, agents=[chat, plain, explode], audit_path=audit)
"""
