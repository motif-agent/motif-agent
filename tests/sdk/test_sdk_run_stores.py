import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tystio.agent._internal.runtime.runs.run_identity import ExternalRunId, RunSequence
from tystio.agent.app import FileEffectJournal, FileRunStore
from tystio.agent.ext.storage.records import RecordCorrupt
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.sdk import (
    AgentRegistry,
    Context,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    InMemoryRunStore,
    JournaledBackend,
    PolicyLayer,
    RunStore,
    Runtime,
    SecurityConfig,
    register,
)
from tystio.agent.sdk.execution._records import EffectEntry, RunRecord, RunState
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry

STARTED_AT = datetime(2026, 12, 17, tzinfo=UTC)
RUN_IDS = ("run-1", "orders:2026%", "주문-17", "a" * 300)
sent: list[str] = []


def record_of(run_id: str, state: RunState = RunState.RUNNING) -> RunRecord:
    identity = RunSequence().allocate(ExternalRunId(STARTED_AT, run_id))
    record = RunRecord.started(ExecutionRequest(run_id, "agent", {"n": 1}), identity)
    return replace(record, state=state)


StoreFactory = Callable[[Path], RunStore]
STORES: dict[str, StoreFactory] = {
    "memory": lambda directory: InMemoryRunStore(),
    "file": lambda directory: FileRunStore(directory / "runs"),
}


@pytest.fixture(params=sorted(STORES))
def store(request: pytest.FixtureRequest, tmp_path: Path) -> RunStore:
    factory: StoreFactory = STORES[request.param]
    return factory(tmp_path)


@pytest.mark.parametrize("run_id", RUN_IDS)
def test_a_saved_record_loads_back_equal(store: RunStore, run_id: str) -> None:
    record = record_of(run_id)
    store.save(record)
    assert store.load(run_id) == record


def test_an_unknown_run_loads_as_none(store: RunStore) -> None:
    assert store.load("missing") is None
    assert store.running() == ()


def test_a_later_save_replaces_the_record(store: RunStore) -> None:
    store.save(record_of("run-1"))
    entry = EffectEntry(EffectState.CONFIRMED, b"{}".hex())
    finished = replace(
        record_of("run-1", RunState.COMPLETED),
        result=ExecutionResult("run-1", ExecutionStatus.COMPLETED, {"ok": True}),
        effects={"e1": entry},
    )
    store.save(finished)
    assert store.load("run-1") == finished
    assert store.running() == ()


def test_running_lists_only_runs_that_have_not_ended(store: RunStore) -> None:
    for run_id in RUN_IDS:
        store.save(record_of(run_id))
    interrupted = ExecutionResult("run-1", ExecutionStatus.INTERRUPTED, None, "stopped")
    store.save(replace(record_of("run-1", RunState.INTERRUPTED), result=interrupted))
    assert sorted(store.running()) == sorted(RUN_IDS[1:])


def test_the_file_store_keeps_records_across_instances(tmp_path: Path) -> None:
    record = record_of("orders:2026%")
    FileRunStore(tmp_path).save(record)
    reopened = FileRunStore(tmp_path)
    assert reopened.running() == ("orders:2026%",)
    assert reopened.load("orders:2026%") == record


def rewrite(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    from tystio.agent.kernel.digest import canonical_bytes, canonical_json, digest_of_bytes

    document = json.loads(path.read_text("utf-8"))
    change(document["value"])
    value = document["value"]
    path.write_text(
        canonical_json({"content_digest": digest_of_bytes(canonical_bytes(value)), "value": value}),
        "utf-8",
    )


def stored_file(directory: Path, run_id: str) -> Path:
    return directory / f"{hashlib.sha256(run_id.encode('utf-8')).hexdigest()}.json"


def test_a_record_filed_under_another_run_is_refused(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    store.save(record_of("run-1"))
    stored_file(tmp_path, "run-1").rename(stored_file(tmp_path, "run-2"))
    with pytest.raises(RecordCorrupt, match="ext/storage/runs.py: run-2: .*another run"):
        store.load("run-2")
    with pytest.raises(RecordCorrupt, match="file name does not match its run"):
        store.running()


def test_a_record_that_is_not_a_run_record_is_refused(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    store.save(record_of("run-1"))
    rewrite(stored_file(tmp_path, "run-1"), lambda value: value.pop("state"))
    with pytest.raises(RecordCorrupt, match="ext/storage/runs.py: run-1: not a run record"):
        store.load("run-1")


def test_running_names_every_untrusted_record_at_once(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    for run_id in ("run-1", "run-2", "run-3"):
        store.save(record_of(run_id))
    rewrite(stored_file(tmp_path, "run-1"), lambda value: value.pop("state"))
    rewrite(stored_file(tmp_path, "run-3"), lambda value: value.pop("identity"))
    with pytest.raises(RecordCorrupt) as refused:
        store.running()
    message = str(refused.value)
    assert message.startswith("ext/storage/runs.py: running: 2 stored record(s) cannot be trusted")
    assert message.count("not a run record") == 2


def test_running_skips_files_no_record_key_could_name(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    store.save(record_of("run-1"))
    (tmp_path / ".editor-backup.json").write_text("{}", "utf-8")
    (tmp_path / "notes copy.json").write_text("{}", "utf-8")
    assert store.running() == ("run-1",)


def test_an_edited_record_fails_its_digest(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    store.save(record_of("run-1"))
    path = stored_file(tmp_path, "run-1")
    path.write_text(path.read_text("utf-8").replace('"running"', '"completed"'), "utf-8")
    with pytest.raises(RecordCorrupt, match="content digest mismatch"):
        store.load("run-1")


@register("mail", "send", key="to", key_scope="run")
async def send(to: str) -> dict[str, str]:
    sent.append(to)
    return {"sent": to}


async def notify(ctx: Context) -> Any:
    return await ctx.tool(send, to="a@example.com")


def durable_backend(data: Path) -> tuple[JournaledBackend, Runtime]:
    agents = AgentRegistry()
    agents.register("notify", notify)
    journal = FileEffectJournal(data / "effects.journal")
    runtime = Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=SecurityConfig.development(),
        adapters={},
        journal=journal,
        registered=[send],
    )
    store = FileRunStore(data / "runs")
    return JournaledBackend(runtime, agents, journal=journal, store=store), runtime


async def test_a_run_cut_off_before_its_end_was_saved_resumes_without_sending_again(
    tmp_path: Path,
) -> None:
    sent.clear()
    first, first_runtime = durable_backend(tmp_path)
    done = await first.run(ExecutionRequest("run-1", "notify"))
    await first_runtime.aclose()
    assert done.output == {"sent": "a@example.com"}
    store = FileRunStore(tmp_path / "runs")
    stored = store.load("run-1")
    assert stored is not None
    store.save(replace(stored, state=RunState.RUNNING, result=None))

    restarted, restarted_runtime = durable_backend(tmp_path)
    assert await restarted.arecover_interrupted() == ("run-1",)
    resumed = await restarted.resume("run-1")
    assert resumed.status is ExecutionStatus.COMPLETED
    assert resumed.output == {"sent": "a@example.com"}
    assert sent == ["a@example.com"]
    await restarted_runtime.aclose()
