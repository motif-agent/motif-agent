import ast
import importlib.util
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_structure", ROOT / "scripts" / "check_structure.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def codes(findings: Iterable[Any]) -> list[str]:
    return [finding.code for finding in findings]


def trees(**sources: str) -> dict[str, ast.Module]:
    return {f"{name}.py": ast.parse(source) for name, source in sources.items()}


OWNER = "class Owner:\n    def __init__(self):\n        self._secret = 1\n"
READER = "def peek(owner):\n    return owner._secret\n"


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main([]) == 0
    assert capsys.readouterr().err == ""


def test_reading_another_modules_private_name_needs_a_friends_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    modules = trees(owner=OWNER, reader=READER)
    monkeypatch.setattr(checker, "FRIENDS", {})
    assert codes(checker.private_access(modules)) == ["STR101"]
    monkeypatch.setattr(checker, "FRIENDS", {"owner.py": {"reader.py": "reads the secret"}})
    assert codes(checker.private_access(modules)) == []


def test_a_module_reads_its_own_private_names_and_those_of_self() -> None:
    modules = trees(owner=OWNER + "\n\ndef peek(owner):\n    return owner._secret\n")
    assert codes(checker.private_access(modules)) == []


def test_an_annotated_receiver_names_the_owner_even_when_the_reader_has_the_same_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(checker, "FRIENDS", {})
    reader = (
        "from owner import Owner\n\n\nclass Reader:\n    def __init__(self):\n"
        "        self._secret = 2\n\n    def peek(self, owner: Owner):\n"
        "        return owner._secret\n"
    )
    assert codes(checker.private_access(trees(owner=OWNER, reader=reader))) == ["STR101"]
    unannotated = reader.replace("owner: Owner", "owner")
    assert codes(checker.private_access(trees(owner=OWNER, reader=unannotated))) == []


def test_importing_a_private_name_from_another_package_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(checker, "FRIENDS", {})
    modules = {"sdk/runtime.py": ast.parse("from motif.agent.core.ids import _fresh\n")}
    assert codes(checker.private_access(modules)) == ["STR101"]
    inside = {"core/user.py": ast.parse("from motif.agent.core._ids import fresh\n")}
    assert codes(checker.private_access(inside)) == []


@pytest.mark.parametrize(
    "source",
    [
        "CACHE = {}\n",
        "SEEN: list[str] = []\n",
        "import weakref\nLIVE = weakref.WeakSet()\n",
        "def bump():\n    global COUNT\n",
    ],
)
def test_mutable_module_state_is_reported(source: str) -> None:
    found = checker.module_state(Path("demo.py"), "demo.py", ast.parse(source))
    assert codes(found) == ["STR102"]


def test_listed_module_state_and_constants_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(checker, "MODULE_STATE", {"demo.py:_LIVE": "one per process"})
    source = "_LIVE = {}\nNAMES = ('a', 'b')\nLIMITS = frozenset({1})\n__all__ = ['NAMES']\n"
    assert codes(checker.module_state(Path("demo.py"), "demo.py", ast.parse(source))) == []


def pair_findings(body: str) -> list[str]:
    return codes(checker.sync_async_pairs(Path("demo.py"), ast.parse(body)))


def test_a_sync_and_async_pair_that_share_no_code_is_reported() -> None:
    source = (
        "class Gate:\n"
        "    def check(self, value):\n        return value > 1\n"
        "    async def acheck(self, value):\n        return value >= 1\n"
    )
    assert pair_findings(source) == ["STR103"]


@pytest.mark.parametrize(
    "bodies",
    [
        ("return self._judge(value)", "return self._judge(value)"),
        ("return run(self.acheck(value))", "return await self.acheck(value)"),
        ("self.close()", "await self.aclose()"),
        ("raise NotImplementedError('async only')", "return value"),
        ("return self", "return self"),
    ],
)
def test_a_pair_that_shares_one_path_passes(bodies: tuple[str, str]) -> None:
    sync, asynchronous = bodies
    source = (
        "class Gate:\n"
        f"    def check(self, value):\n        {sync}\n"
        f"    async def acheck(self, value):\n        {asynchronous}\n"
    )
    assert pair_findings(source) == []


def test_two_public_classes_with_one_name_are_reported() -> None:
    modules = trees(first="class Slot: ...\n", second="class Slot: ...\nclass _Private: ...\n")
    modules |= trees(third="class _Private: ...\n")
    assert codes(checker.duplicate_classes(modules)) == ["STR104"]


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        ("time.sleep(0.1)", ["STR105"]),
        ("asyncio.sleep(5)", ["STR105"]),
        ("asyncio.sleep(seconds)", ["STR105"]),
        ("asyncio.sleep(0)", []),
    ],
)
def test_a_test_that_waits_on_the_wall_clock_is_reported(call: str, expected: list[str]) -> None:
    path = ROOT / "tests" / "demo.py"
    assert codes(checker.real_time_sleeps(path, ast.parse(call))) == expected


def test_a_listed_real_time_test_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(checker, "REAL_TIME_TESTS", {"tests/demo.py": "a real thread"})
    path = ROOT / "tests" / "demo.py"
    assert codes(checker.real_time_sleeps(path, ast.parse("time.sleep(1)"))) == []


def test_an_entry_for_a_file_that_is_gone_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(checker, "FRIENDS", {"gone.py": {"sdk/profile.py": "reason"}})
    monkeypatch.setattr(checker, "MODULE_STATE", {"gone.py:_X": "reason"})
    monkeypatch.setattr(checker, "REAL_TIME_TESTS", {"tests/gone.py": "reason"})
    stale = checker.stale_entries()
    assert len(stale) == 3
    assert all("names a file that does not exist" in entry for entry in stale)


def test_a_function_named_like_another_modules_export_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(checker, "SHARED_FUNCTION_NAMES", {})
    exporter = "def split():\n    pass\n\n\n__all__ = ['split']\n"
    helper = "def split():\n    pass\n"
    modules = trees(exporter=exporter, helper=helper)
    assert codes(checker.shared_function_names(modules)) == ["STR106"]
    monkeypatch.setattr(checker, "SHARED_FUNCTION_NAMES", {"split": "two namespaces"})
    assert codes(checker.shared_function_names(modules)) == []


def test_module_helpers_that_nobody_exports_may_share_a_name() -> None:
    helper = "def refused():\n    pass\n"
    assert codes(checker.shared_function_names(trees(one=helper, two=helper))) == []


def test_a_name_exported_by_its_package_counts_as_exported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(checker, "SHARED_FUNCTION_NAMES", {})
    modules = {
        "blocks/x/__init__.py": ast.parse("__all__ = ['run']\n"),
        "blocks/x/block.py": ast.parse("def run():\n    pass\n"),
        "core/other.py": ast.parse("def run():\n    pass\n"),
    }
    assert codes(checker.shared_function_names(modules)) == ["STR106"]


def test_a_real_time_entry_without_a_wall_clock_wait_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    quiet = tmp_path / "test_quiet.py"
    quiet.write_text("import asyncio\n\n\nasync def test_it():\n    await asyncio.sleep(0)\n")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "CORE", tmp_path)
    monkeypatch.setattr(checker, "FRIENDS", {})
    monkeypatch.setattr(checker, "MODULE_STATE", {})
    monkeypatch.setattr(checker, "REAL_TIME_TESTS", {"test_quiet.py": "was slow once"})
    assert checker.stale_entries() == [
        "REAL_TIME_TESTS: test_quiet.py no longer waits on the wall clock; remove the entry"
    ]


def test_engines_are_built_only_in_assembly() -> None:
    source = ast.parse("gate = ReleaseGate(authority)\nother = Something()\n")
    outside = list(
        checker.wiring_outside_assembly(checker.ROOT / "x.py", "sdk/execution/runtime.py", source)
    )
    assert [finding.code for finding in outside] == ["STR107"]
    assert "ReleaseGate" in str(outside[0])
    inside = checker.wiring_outside_assembly(
        checker.ROOT / "x.py", "sdk/execution/assembly.py", source
    )
    assert list(inside) == []


def test_only_the_run_engine_reads_frames() -> None:
    source = ast.parse("from motif.agent.sdk.execution.frame import frame_of, Frame\n")
    outside = list(checker.engine_access_outside(checker.ROOT / "x.py", "bridge/http.py", source))
    assert [finding.code for finding in outside] == ["STR108"]
    inside = checker.engine_access_outside(checker.ROOT / "x.py", "sdk/agents/x.py", source)
    assert list(inside) == []


def test_allow_list_entries_that_nothing_needs_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(checker, "FRIENDS", {"owner.py": {"reader.py": "r", "other.py": "r"}})
    monkeypatch.setattr(checker, "MODULE_STATE", {"owner.py:_SEEN": "r", "state.py:_SEEN": "r"})
    monkeypatch.setattr(checker, "SHARED_FUNCTION_NAMES", {"split": "r", "gone": "r"})
    exporter = "def split():\n    pass\n\n\n__all__ = ['split']\n"
    modules = trees(
        owner=OWNER,
        reader=READER,
        other="def quiet():\n    pass\n",
        state="_SEEN = set()\n",
        exporter=exporter,
        helper="def split():\n    pass\n",
    )
    assert checker.unused_entries(modules) == [
        "FRIENDS: owner.py: other.py reads nothing private of owner.py; remove the entry",
        "MODULE_STATE: owner.py:_SEEN is not mutable module state; remove the entry",
        "SHARED_FUNCTION_NAMES: gone is no longer exported by two modules; remove the entry",
    ]
