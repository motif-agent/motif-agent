import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from motif.agent.core.digest import canonical_json, digest_of_bytes
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.ext.replay.recording import (
    FileRecordVault,
    Recorder,
    RecordingCorrupt,
    RecordingLedger,
    RecordVault,
    Replayer,
    ReplayMiss,
)

T0 = datetime(2026, 5, 1, tzinfo=UTC)
READERS = frozenset({"replay"})
ME = PrincipalRef("user", "u")


def clock() -> datetime:
    return T0


def operation(resource: str, action: str = "lookup") -> Operation:
    return Operation(
        OperationKind.TOOL_CALL, PrincipalContext(ME, ME, ME, "t"), resource, action, "0" * 64
    )


CRM = operation("crm")
BILLING = operation("billing")


def file_vault(path: Path) -> FileRecordVault:
    return FileRecordVault(path, clock, timedelta(hours=1), READERS)


def vaults(tmp_path: Path) -> list[RecordVault | FileRecordVault]:
    return [RecordVault(clock, timedelta(hours=1), READERS), file_vault(tmp_path / "v")]


@pytest.mark.parametrize("kind", ["memory", "file"])
async def test_the_same_payload_on_two_routes_replays_each_routes_own_answer(
    tmp_path: Path, kind: str
) -> None:
    vault = vaults(tmp_path)[0 if kind == "memory" else 1]
    recorder = Recorder(vault, RecordingLedger(), clock, label="rec")

    async def crm(content: bytes, op: Operation) -> bytes:
        return b'{"from":"crm"}'

    async def billing(content: bytes, op: Operation) -> bytes:
        return b'{"from":"billing"}'

    payload = b'{"id":42}'
    await recorder.wrap(crm)(payload, CRM)
    await recorder.wrap(billing)(payload, BILLING)

    replay = Replayer(vault).adapter()
    assert await replay(payload, BILLING) == b'{"from":"billing"}'
    assert await replay(payload, CRM) == b'{"from":"crm"}'
    with pytest.raises(ReplayMiss):
        await replay(payload, operation("crm", "delete"))


@pytest.mark.parametrize("kind", ["memory", "file"])
async def test_concurrent_same_digest_calls_replay_in_call_start_order(
    tmp_path: Path, kind: str
) -> None:
    vault = vaults(tmp_path)[0 if kind == "memory" else 1]
    recorder = Recorder(vault, RecordingLedger(), clock, label="rec")
    gates = [asyncio.Event(), asyncio.Event()]
    started = 0

    async def model(content: bytes, op: Operation) -> bytes:
        nonlocal started
        mine = started
        started += 1
        await gates[mine].wait()
        return f'{{"answer":"call-{mine + 1}"}}'.encode()

    wrapped = recorder.wrap(model)
    first = asyncio.ensure_future(wrapped(b"same", CRM))
    second = asyncio.ensure_future(wrapped(b"same", CRM))
    await asyncio.sleep(0)
    gates[1].set()
    await second
    gates[0].set()
    live = [await first, await second]
    assert live == [b'{"answer":"call-1"}', b'{"answer":"call-2"}']

    replay = Replayer(vault).adapter()
    replayed = await asyncio.gather(replay(b"same", CRM), replay(b"same", CRM))
    assert list(replayed) == live


async def test_new_recordings_carry_the_route_and_a_format_version(tmp_path: Path) -> None:
    vault = file_vault(tmp_path)
    ledger = RecordingLedger()

    async def echo(content: bytes, op: Operation) -> bytes:
        return content

    await Recorder(vault, ledger, clock, label="rec").wrap(echo)(b"x", CRM)
    (path,) = tmp_path.iterdir()
    document = json.loads(path.read_bytes())
    assert document["format"] == 2
    assert document["route"] == ["tool_call", "crm", "lookup"]
    assert document["occurrence"] == 0
    (entry,) = ledger.entries()
    assert entry.route == ("tool_call", "crm", "lookup")
    assert entry.occurrence == 0


def write_legacy(directory: Path, number: int, request: bytes, response: bytes) -> None:
    import base64

    digest = digest_of_bytes(request)
    document = canonical_json(
        {
            "call_id": f"old-{number}",
            "request": base64.b64encode(request).decode(),
            "response": base64.b64encode(response).decode(),
            "error": None,
            "expires_at": (T0 + timedelta(hours=1)).isoformat(),
            "request_digest": digest,
        }
    )
    name = f"{number:012d}-{digest[:16]}.recording.json"
    (directory / name).write_bytes(document.encode())


async def test_an_old_recording_without_a_route_is_refused_with_the_fix(
    tmp_path: Path,
) -> None:
    write_legacy(tmp_path, 1, b"q", b"first")
    replay = Replayer(file_vault(tmp_path)).adapter()
    with pytest.raises(RecordingCorrupt, match="cannot be read"):
        await replay(b"q", CRM)


def test_the_corrupt_old_recording_names_its_format() -> None:
    from motif.agent.ext.replay.recording import _stored_identity

    with pytest.raises(ValueError, match="recordings without a route are no longer read"):
        _stored_identity({"call_id": "old-1"})


@pytest.mark.parametrize("occurrence", [-1, True, "0"])
def test_stored_and_new_occurrences_are_refused_with_one_message(
    tmp_path: Path, occurrence: Any
) -> None:
    from motif.agent.ext.replay.recording import _stored_identity

    problem = "ext/replay/recording.py: occurrence: must be at least 0"
    vault = file_vault(tmp_path)
    with pytest.raises(ValueError, match=problem):
        vault.store("c", b"q", b"r", None, route=CRM.route, occurrence=occurrence)
    vault.store("c", b"q", b"r", None, route=CRM.route, occurrence=0)
    (path,) = tmp_path.iterdir()
    document = json.loads(path.read_bytes())
    document["occurrence"] = occurrence
    with pytest.raises(ValueError, match=problem):
        _stored_identity(document)


@pytest.mark.parametrize(
    "change",
    [{"format": 3}, {"route": ["tool_call", "crm"]}, {"occurrence": -1}, {"occurrence": "0"}],
)
def test_malformed_identity_fields_are_reported_as_corrupt(
    tmp_path: Path, change: dict[str, object]
) -> None:
    vault = file_vault(tmp_path)
    vault.store("c", b"q", b"r", None, route=CRM.route, occurrence=0)
    (path,) = tmp_path.iterdir()
    document = json.loads(path.read_bytes())
    document.update(change)
    path.write_bytes(json.dumps(document).encode())
    with pytest.raises(RecordingCorrupt):
        vault.find("replay", digest_of_bytes(b"q"), 0, route=CRM.route)
