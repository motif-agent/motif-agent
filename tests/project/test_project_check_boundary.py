import ast
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

import workspace
from tystio.agent.blocks import pii

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_boundary", ROOT / "scripts" / "check_boundary.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()
CORE_FILE = checker.CORE / "blocks" / "example.py"
PACK_FILE = ROOT / "packs" / "language" / "ko" / "src" / "tystio" / "packs" / "ko" / "example.py"


def problems_in(source: str, path: Path, pack: str | None = None) -> list[str]:
    module = ast.parse(source)
    found = list(checker.import_problems(path, module, pack))
    if pack is None:
        found += checker.literal_problems(path, module)
    return found


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main([]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert checker.ALLOWED == {}
    assert sorted(checker.ALLOWED_RUN_TIME) == [
        "agent/app/__init__.py",
        "agent/blocks/catalog.py",
        "agent/blocks/document/provider.py",
    ]


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        ("import tystio.packs.ko", "import the pack module tystio.packs.ko"),
        ("from tystio.packs.kr import patterns", "import the pack module tystio.packs.kr"),
        ('WORDS = ("내일", "모레")', "Hangul, Han or kana"),
        ('UNITS = {"万": 10000}', "Hangul, Han or kana"),
        ('KANA = "きょう"', "Hangul, Han or kana"),
        (r'PHONE = r"(?:\+82|0)10"', "country calling code"),
        ('PHONE = "+1 555 0100"', "country calling code"),
    ],
)
def test_the_standard_blocks_hold_no_pack_import_or_language_data(
    source: str, problem: str
) -> None:
    [reported] = problems_in(source, CORE_FILE)
    assert problem in reported
    assert reported.startswith("agent/blocks/example.py:1:")


@pytest.mark.parametrize(
    "source",
    [
        '"""Read 내일 and 三万五 in docstrings."""',
        'def read() -> None:\n    """내일."""',
        "# 내일 in a comment",
        'SENTENCE_END = r"[.!?。！？](?=\\s)"',
        'VERSION = "a+b" + "1+2"',
        "from tystio.agent.contracts import ParsedNumber",
    ],
)
def test_docstrings_comments_punctuation_and_arithmetic_pass(source: str) -> None:
    assert problems_in(source, CORE_FILE) == []


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        ("from tystio.agent.blocks._internal import rules", "internal path"),
        ("import tystio.agent.app._private", "internal path"),
        ("from tystio.packs.kr import patterns", "imports only lower-layer packs"),
    ],
)
def test_a_pack_uses_only_public_paths_and_no_other_pack(source: str, problem: str) -> None:
    [reported] = problems_in(source, PACK_FILE, "ko")
    assert problem in reported


def test_a_pack_may_import_public_paths_and_itself() -> None:
    source = "from tystio.agent.blocks.pii import Patterns\nfrom tystio.packs.ko import number"
    assert problems_in(source, PACK_FILE, "ko") == []


@pytest.mark.skipif(not (ROOT / "src").is_dir(), reason="no core source in this repository")
def test_stale_and_missing_exceptions_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed = {
        **checker.ALLOWED,
        "agent/blocks/chunk/service.py": checker.Allowed("nothing to allow"),
        "agent/blocks/gone.py": checker.Allowed("removed"),
    }
    monkeypatch.setattr(checker, "ALLOWED", allowed)
    assert checker.problems() == [
        "agent/blocks/chunk/service.py: is allowed but has nothing left to allow",
        "agent/blocks/gone.py: is allowed but does not exist",
    ]


def test_stale_and_missing_test_exceptions_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed = {
        **checker.ALLOWED_TESTS,
        "tests/conftest.py": checker.Allowed("nothing to allow"),
        "tests/gone.py": checker.Allowed("removed"),
    }
    monkeypatch.setattr(checker, "ALLOWED_TESTS", allowed)
    assert checker.core_test_problems() == [
        "tests/conftest.py: is allowed but has nothing left to allow",
        "tests/gone.py: is allowed but does not exist",
    ]


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        ("from tystio.packs import ko", "a core test imports the pack module tystio.packs.ko"),
        ("import tystio.packs.kr.patterns", "a core test imports the pack module tystio.packs.kr"),
        ('import_module("tystio.packs.zh")', "imports the pack module tystio.packs.zh at run time"),
    ],
)
def test_core_tests_import_no_pack(source: str, problem: str) -> None:
    path = checker.CORE_TESTS / "blocks" / "test_blocks_example.py"
    [reported] = checker.test_problems(path, ast.parse(source))
    assert reported.startswith("tests/blocks/test_blocks_example.py:1: ")
    assert problem in reported


def test_core_tests_may_import_the_standard_blocks() -> None:
    path = checker.CORE_TESTS / "blocks" / "test_blocks_example.py"
    source = "from tystio.agent.blocks import pii\nimport tystio.agent"
    assert list(checker.test_problems(path, ast.parse(source))) == []


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        ("from tystio.packs import ko", []),
        ("from tystio.packs.ko import number", []),
        (
            "from tystio.packs.kr import patterns",
            [
                "packs/language/ko/tests/test_ko_x.py:1: the tests of pack ko import another "
                "pack, tystio.packs.kr.patterns; each pack is tested with only the core installed"
            ],
        ),
    ],
)
def test_pack_tests_import_no_other_pack(source: str, reported: list[str]) -> None:
    path = ROOT / "packs" / "language" / "ko" / "tests" / "test_ko_x.py"
    assert list(checker.pack_test_problems(path, ast.parse(source), "ko")) == reported


def test_the_core_holds_no_pack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    core = tmp_path / "src" / "tystio"
    (core / "agent").mkdir(parents=True)
    (core / "packs" / "__pycache__").mkdir(parents=True)
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "SOURCE", core)
    monkeypatch.setattr(checker, "CORE", core / "agent")
    monkeypatch.setattr(checker, "CORE_TESTS", tmp_path / "tests")
    monkeypatch.setattr(checker, "ALLOWED_TESTS", {})
    monkeypatch.setattr(checker, "ALLOWED_UPWARD", {})
    monkeypatch.setattr(checker, "ALLOWED_RUN_TIME", {})
    assert checker.problems() == []
    (core / "packs" / "ko").mkdir()
    (core / "packs" / "ko" / "__init__.py").write_text("", "utf-8")
    assert checker.problems() == [
        "packs: the core holds no pack; a pack lives in packs/<group>/<pack>/"
    ]


def test_the_standard_pii_patterns_hold_no_country_data() -> None:
    assert set(pii.DEFAULT_PATTERNS) == {"email", "card_number"}


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        (
            "from tystio.agent.blocks.pii import find_pii",
            "imports tystio.agent.blocks.pii.find_pii, which is not in the __all__",
        ),
        (
            "from tystio.agent.app.pack import RESERVED",
            "imports tystio.agent.app.pack.RESERVED, which is not in the __all__",
        ),
        (
            "import tystio.agent.blocks.pii.service",
            "imports tystio.agent.blocks.pii.service, a module without __all__",
        ),
        (
            "from tystio.agent.blocks.missing import thing",
            "imports tystio.agent.blocks.missing.thing, which is not in the __all__",
        ),
    ],
)
def test_a_pack_imports_only_names_in_the_target_all(source: str, problem: str) -> None:
    [reported] = checker.public_problems(PACK_FILE, ast.parse(source), "ko")
    assert problem in reported
    assert reported.startswith("packs/language/ko/src/tystio/packs/ko/example.py:1: pack ko")


def test_a_pack_may_import_exported_names_and_public_submodules() -> None:
    source = (
        "from tystio.agent.blocks import date as dates\n"
        "from tystio.agent.blocks.pii import Patterns, detect\n"
        "import tystio.agent.blocks.pii\n"
        "from tystio.packs.ko import number\n"
    )
    assert list(checker.public_problems(PACK_FILE, ast.parse(source), "ko")) == []


@pytest.mark.parametrize(
    "source",
    [
        'importlib.import_module("tystio.packs.ko")',
        'import_module("tystio.packs.kr.patterns")',
        '__import__("tystio.packs.kr")',
        'importlib.import_module(".ko", "tystio.packs")',
        'importlib.import_module(".ko", package="tystio.packs")',
        'importlib.import_module("tystio" + ".packs.ko")',
        'NAME = "tystio.packs.ko"\nimportlib.import_module(NAME)',
        'PACKS = "tystio.packs"\nimportlib.import_module(f"{PACKS}.ko")',
        'from importlib import import_module as load\nload("tystio.packs.ko")',
        'importlib.util.find_spec("tystio.packs.ko")',
        'pkgutil.resolve_name("tystio.packs.ko:patterns")',
    ],
)
def test_the_standard_blocks_import_no_pack_at_run_time(source: str) -> None:
    [reported] = checker.import_problems(CORE_FILE, ast.parse(source), None)
    assert "import the pack module tystio.packs.ko" in reported or "tystio.packs.kr" in reported
    assert reported.endswith("at run time")
    assert reported.startswith("agent/blocks/example.py:")


def test_a_run_time_import_by_a_prefix_reports_the_prefix_and_that_it_cannot_be_read() -> None:
    module = ast.parse('importlib.import_module(f"tystio.packs.{name}")')
    [imported] = checker.import_problems(CORE_FILE, module, None)
    [unread] = checker.run_time_problems(CORE_FILE, module)
    assert "the pack module tystio.packs at run time" in imported
    assert checker.RUN_TIME_RULE in unread


@pytest.mark.parametrize(
    "source",
    [
        'importlib.import_module("tystio.agent.blocks.pii")',
        'getattr(module, "tystio.packs.ko")',
        'finder.find_spec("tystio.packs.ko")',
    ],
)
def test_other_run_time_imports_pass(source: str) -> None:
    module = ast.parse(source)
    assert list(checker.import_problems(CORE_FILE, module, None)) == []
    assert list(checker.run_time_problems(CORE_FILE, module)) == []


@pytest.mark.parametrize(
    "source",
    [
        "importlib.import_module(name)",
        'importlib.import_module(".ko", package)',
        '__import__("ko", globals(), locals(), [], 1)',
        'importlib.import_module(f"tystio.agent.{part}")',
    ],
)
def test_a_run_time_import_must_name_its_module(source: str) -> None:
    [reported] = checker.run_time_problems(PACK_FILE, ast.parse(source))
    assert reported.startswith("packs/language/ko/src/tystio/packs/ko/example.py:1: ")
    assert checker.RUN_TIME_RULE in reported


@pytest.mark.parametrize(
    ("path", "source", "target"),
    [
        (checker.CORE / "kernel" / "example.py", 'import_module("tystio.agent.app")', "app"),
        (checker.CORE / "blocks" / "example.py", '__import__("tystio.agent.cli.commands")', "cli"),
    ],
)
def test_a_part_of_the_core_does_not_import_a_higher_layer_at_run_time(
    path: Path, source: str, target: str
) -> None:
    found, _ = layer_problems_in(source, path)
    [reported] = found
    assert f"imports tystio.agent.{target}" in reported
    assert f"at run time; {checker.CORE_LAYER_RULE}" in reported


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        ('importlib.import_module("tystio.packs.kr")', "imports tystio.packs.kr at run time"),
        ('__import__("tystio.agent.blocks._rules")', "internal path tystio.agent.blocks._rules"),
    ],
)
def test_a_pack_keeps_its_import_rules_at_run_time(source: str, problem: str) -> None:
    [reported] = problems_in(source, PACK_FILE, "ko")
    assert problem in reported


@pytest.mark.parametrize(
    ("source", "tests"),
    [
        ('importlib.import_module("tystio.agent.core.kernel")', False),
        ('importlib.import_module("tystio.agent.app.build")', True),
    ],
)
def test_a_pack_imports_the_core_only_from_the_pack_parts_at_run_time(
    source: str, *, tests: bool
) -> None:
    [reported] = checker.pack_part_problems(PACK_FILE, ast.parse(source), "ko", tests=tests)
    assert "at run time;" in reported


def test_pack_tests_import_no_other_pack_at_run_time() -> None:
    path = ROOT / "packs" / "language" / "ko" / "tests" / "test_ko_x.py"
    source = 'importlib.import_module("tystio.packs.kr")'
    [reported] = checker.pack_test_problems(path, ast.parse(source), "ko")
    assert "another pack, tystio.packs.kr at run time" in reported


@pytest.mark.parametrize(
    "source",
    [
        "from . import number",
        "from ..kr import patterns",
        "from ...agent.core import kernel",
    ],
)
def test_a_relative_import_is_reported(source: str) -> None:
    [reported] = checker.relative_problems(PACK_FILE, ast.parse(source))
    assert reported.startswith("packs/language/ko/src/tystio/packs/ko/example.py:1: ")
    assert checker.RELATIVE_RULE in reported


def test_core_tests_import_absolutely() -> None:
    path = checker.CORE_TESTS / "blocks" / "test_blocks_example.py"
    [reported] = checker.test_problems(path, ast.parse("from .support import thing"))
    assert checker.RELATIVE_RULE in reported


@pytest.mark.skipif(not (ROOT / "src").is_dir(), reason="no core source in this repository")
def test_stale_and_missing_run_time_exceptions_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allowed = {
        **checker.ALLOWED_RUN_TIME,
        "agent/cli/commands.py": checker.Allowed("reads its constant"),
        "agent/blocks/gone.py": checker.Allowed("removed"),
    }
    monkeypatch.setattr(checker, "ALLOWED_RUN_TIME", allowed)
    assert checker.problems() == [
        "agent/cli/commands.py: may import at run time but no longer does",
        "agent/blocks/gone.py: may import at run time but does not exist",
    ]


@pytest.mark.parametrize(
    "character",
    [
        "ｶ",
        "ﾡ",
        "ꥠ",
        "ힰ",
        "豈",
        "\U00020000",
        "\U0003134f",
    ],
)
def test_halfwidth_extended_and_compatibility_scripts_are_reported(character: str) -> None:
    [reported] = problems_in(f"WORD = {character!r}", CORE_FILE)
    assert "Hangul, Han or kana" in reported


@pytest.mark.parametrize("text", ["＋82 10", "＋８２", "+８２"])
def test_fullwidth_calling_codes_are_reported(text: str) -> None:
    [reported] = problems_in(f"PHONE = {text!r}", CORE_FILE)
    assert "country calling code" in reported


def test_halfwidth_punctuation_passes() -> None:
    assert problems_in('END = "\\uff61\\uff62\\uff63\\uff64\\uff65"', CORE_FILE) == []


def project(root: Path, group: str, name: str, packs: list[str]) -> workspace.PackProject:
    directory = root / "packs" / group / name
    directory.mkdir(parents=True)
    listed = ", ".join(f'"{item}"' for item in packs)
    (directory / "pyproject.toml").write_text(f"[tool.tystio]\npacks = [{listed}]\n", "utf-8")
    return workspace.PackProject(directory)


def test_a_pack_may_import_a_lower_layer_it_declares(tmp_path: Path) -> None:
    ko = project(tmp_path, "language", "ko", [])
    kr = project(tmp_path, "locale", "kr", ["ko"])
    tax = project(tmp_path, "domain", "tax", ["kr", "labor"])
    labor = project(tmp_path, "domain", "labor", [])
    projects = (ko, kr, tax, labor)
    assert checker.lower_layers(kr, projects) == frozenset({"ko"})
    assert checker.lower_layers(tax, projects) == frozenset({"kr"})
    assert checker.lower_layers(ko, projects) == frozenset()
    assert list(checker.declared_problems(kr, projects)) == []
    [problem] = checker.declared_problems(tax, projects)
    assert problem == (
        "packs/domain/tax/pyproject.toml: [tool.tystio] packs lists 'labor', "
        "which is not a lower-layer pack"
    )


def test_an_allowed_pack_import_passes_and_others_still_fail() -> None:
    path = ROOT / "packs" / "domain" / "tax" / "src" / "tystio" / "packs" / "tax" / "income.py"
    module = ast.parse("from tystio.packs.ko import number\nfrom tystio.packs.labor import pay\n")
    found = list(checker.import_problems(path, module, "tax", allowed=frozenset({"ko"})))
    assert len(found) == 1
    assert "pack tax imports tystio.packs.labor.pay" in found[0]


def test_pack_tests_may_import_the_packs_their_pack_depends_on() -> None:
    path = ROOT / "packs" / "domain" / "tax" / "tests" / "test_tax_income.py"
    module = ast.parse("from tystio.packs.ko import number\n")
    assert list(checker.pack_test_problems(path, module, "tax", allowed=frozenset({"ko"}))) == []


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        ("from tystio.agent.contracts import Money", 1),
        ("from tystio.agent.contracts.money import Money", 1),
        ("from tystio.agent.contracts import Validation", 0),
    ],
)
def test_a_locale_pack_does_not_deal_in_money(source: str, reported: int) -> None:
    path = ROOT / "packs" / "locale" / "kr" / "src" / "tystio" / "packs" / "kr" / "amount.py"
    found = list(checker.locale_problems(path, ast.parse(source)))
    assert len(found) == reported
    assert all("amounts of money belong in a domain pack" in problem for problem in found)


def layer_problems_in(source: str, path: Path) -> tuple[list[str], set[tuple[str, str]]]:
    used: set[tuple[str, str]] = set()
    return list(checker.layer_problems(path, ast.parse(source), used)), used


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (checker.CORE / "kernel" / "example.py", "from tystio.agent.sdk import Context\n"),
        (checker.CORE / "sdk" / "example.py", "import tystio.agent.app.pack\n"),
        (checker.CORE / "blocks" / "example.py", "from tystio.agent.ext.replay import Vault\n"),
        (checker.CORE / "ext" / "example.py", "from tystio.agent.cli.commands import main\n"),
    ],
)
def test_a_part_of_the_core_does_not_import_its_own_or_a_higher_layer(
    path: Path, source: str
) -> None:
    found, _ = layer_problems_in(source, path)
    assert len(found) == 1
    assert checker.CORE_LAYER_RULE in found[0]


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (
            checker.CORE / "sdk" / "example.py",
            "from tystio.agent.kernel.effects.state import EffectState\n",
        ),
        (checker.CORE / "app" / "example.py", "from tystio.agent.devtools.app import AgentApp\n"),
        (
            checker.CORE / "blocks" / "pii" / "example.py",
            "from tystio.agent.blocks import common\n",
        ),
        (checker.CORE / "__init__.py", "from tystio.agent.app import App\n"),
    ],
)
def test_a_part_of_the_core_may_import_lower_layers_and_itself(path: Path, source: str) -> None:
    assert layer_problems_in(source, path) == ([], set())


def test_an_allowed_upward_import_is_recorded_as_used(monkeypatch: pytest.MonkeyPatch) -> None:
    key = ("agent/devtools/tool.py", "tystio.agent.app.pack")
    monkeypatch.setattr(checker, "ALLOWED_UPWARD", {key: checker.Allowed("a reason")})
    path = checker.CORE / "devtools" / "tool.py"
    found, used = layer_problems_in("from tystio.agent.app.pack import load_pack\n", path)
    assert found == []
    assert used == {key}


def test_the_command_line_sits_above_the_app() -> None:
    path = checker.CORE / "cli" / "commands.py"
    assert layer_problems_in("from tystio.agent.app.pack import load_pack\n", path) == ([], set())
    upward, _ = layer_problems_in(
        "from tystio.agent.cli import commands\n", checker.CORE / "app" / "x.py"
    )
    assert len(upward) == 1


@pytest.mark.parametrize(
    "source", ["from tystio.agent import App\n", "from tystio.agent import Pack as Packed\n"]
)
def test_a_name_from_the_package_itself_counts_as_an_import_of_the_app(source: str) -> None:
    [found], _ = layer_problems_in(source, checker.CORE / "sdk" / "example.py")
    assert found.startswith("agent/sdk/example.py:1: sdk imports tystio.agent.")
    assert layer_problems_in(source, checker.CORE / "cli" / "example.py") == ([], set())
    assert layer_problems_in(
        "from tystio.agent import _surface\n", checker.CORE / "sdk" / "example.py"
    ) == ([], set())


def test_a_module_that_fails_to_import_stops_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(name: str) -> ModuleType:
        raise ModuleNotFoundError("No module named 'httpx2'", name="httpx2")

    monkeypatch.setattr(checker.importlib, "import_module", failing)
    with pytest.raises(checker.CannotImport, match="^tystio.agent.bridge.transport: "):
        checker.exports("tystio.agent.bridge.transport")
    monkeypatch.setattr(checker, "problems", lambda: checker.exports("tystio.agent.x"))
    assert checker.main([]) == 1


def test_a_module_that_does_not_exist_has_no_names() -> None:
    assert checker.exports("tystio.agent.blocks.missing") is None
    assert checker.loaded("tystio.nothing_here.deeper") is None


def test_a_part_without_a_layer_is_reported() -> None:
    found, _ = layer_problems_in("import json\n", checker.CORE / "plugins" / "example.py")
    assert found == ["agent/plugins/example.py: plugins has no layer; add it to CORE_LAYERS"]


def test_stale_upward_exceptions_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed = {
        **checker.ALLOWED_UPWARD,
        ("agent/sdk/basic.py", "tystio.agent.app.pack"): checker.Allowed("removed"),
    }
    monkeypatch.setattr(checker, "ALLOWED_UPWARD", allowed)
    assert checker.problems() == [
        "agent/sdk/basic.py: may import tystio.agent.app.pack but no longer does"
    ]


PACK_TEST_FILE = ROOT / "packs" / "language" / "ko" / "tests" / "test_example.py"


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (
            "from tystio.agent.kernel.values import json_value",
            "tystio.agent.kernel.values.json_value",
        ),
        ("import tystio.agent.kernel.digest", "tystio.agent.kernel.digest"),
        ("from tystio.agent import App", "tystio.agent.App"),
        ("from tystio.agent.app.pack import find_packs", "tystio.agent.app.pack.find_packs"),
        ("from tystio.agent.ext.fileio import read_bytes", "tystio.agent.ext.fileio.read_bytes"),
        (
            "from tystio.agent.sdk.execution.runtime import Runtime",
            "tystio.agent.sdk.execution.runtime.Runtime",
        ),
        ("from tystio.agent.bridge import mediation", "tystio.agent.bridge.mediation"),
    ],
)
def test_a_pack_imports_the_core_only_from_the_pack_parts(source: str, target: str) -> None:
    [reported] = checker.pack_part_problems(PACK_FILE, ast.parse(source), "ko", tests=False)
    assert reported == (
        f"packs/language/ko/src/tystio/packs/ko/example.py:1: pack ko imports {target}; "
        f"{checker.PACK_PART_RULE}"
    )


def test_a_pack_may_import_contracts_sdk_blocks_bridge_and_pack() -> None:
    source = (
        "from tystio.agent.contracts import Money\n"
        "from tystio.agent.sdk import Context, json_value\n"
        "from tystio.agent.blocks import date as dates\n"
        "import tystio.agent.bridge.transport\n"
        "from tystio.agent.bridge import http\n"
        "from tystio.agent.sdk.testing import ToolHarness\n"
        "from tystio.agent.app.pack import Pack\n"
    )
    assert list(checker.pack_part_problems(PACK_FILE, ast.parse(source), "ko", tests=False)) == []


@pytest.mark.parametrize(
    "source",
    ["from tystio.agent import App", "from tystio.agent.app.pack import find_packs, load_pack"],
)
def test_pack_tests_may_also_use_the_app_api(source: str) -> None:
    assert (
        list(checker.pack_part_problems(PACK_TEST_FILE, ast.parse(source), "ko", tests=True)) == []
    )


@pytest.mark.parametrize(
    "source",
    ["import tystio.agent.core.mediation.kernel", "from tystio.agent.app import Module"],
)
def test_pack_tests_do_not_import_the_kernel_or_the_rest_of_the_app(source: str) -> None:
    [reported] = checker.pack_part_problems(PACK_TEST_FILE, ast.parse(source), "ko", tests=True)
    assert reported.endswith(checker.PACK_TEST_RULE)


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        ("import re\nfrom decimal import Decimal\nimport xml.etree.ElementTree", 0),
        ("import zipfile\nfrom io import BytesIO\nzipfile.ZipFile(BytesIO(data))", 0),
        ("from urllib.parse import quote", 0),
        ("from concurrent.futures import Executor", 0),
        ("import asyncio\nasyncio.to_thread(f, data)", 0),
        ("from tystio.agent.sdk import Pack", 0),
        ("import socket", 1),
        ("import os.path", 1),
        ("from pathlib import Path", 1),
        ("from urllib.request import urlopen", 1),
        ("import io", 1),
        ("from io import FileIO", 1),
        ("from concurrent.futures import ProcessPoolExecutor", 1),
        ("import json", 1),
        ("import pypdf", 1),
        ("from importlib import import_module\nimport_module('mmap')", 2),
        ("data = open('x').read()", 1),
        ("import asyncio\nasyncio.to_thread(open, 'x')", 1),
    ],
)
def test_a_pack_outside_the_integration_group_imports_only_listed_modules(
    source: str, reported: int
) -> None:
    found = list(checker.io_problems(PACK_FILE, ast.parse(source), "ko"))
    assert len(found) == reported
    assert all(problem.endswith(checker.PURE_TOOL_RULE) for problem in found)


def test_a_pure_pack_may_import_the_requirements_of_its_extra() -> None:
    [pdf] = [project for project in workspace.pack_projects() if project.name == "pdf"]
    allowed = checker.dependencies(pdf)
    assert allowed == {"pypdf"}
    source = ast.parse("from pypdf import PdfReader\nimport pypdf.generic")
    assert list(checker.io_problems(PACK_FILE, source, "pdf", allowed=allowed)) == []


def test_an_integration_pack_may_import_any_module(monkeypatch: pytest.MonkeyPatch) -> None:
    checked: list[Path] = []

    def record(path: Path, *_: object, **__: object) -> list[str]:
        checked.append(path)
        return []

    monkeypatch.setattr(checker, "io_problems", record)
    assert checker.problems() == []
    integration = [p.directory for p in workspace.pack_projects() if p.group == checker.IO_GROUP]
    assert integration
    assert checked
    assert not any(path.is_relative_to(folder) for path in checked for folder in integration)


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        ('@ko.tool(name="number.parse")\ndef f(): ...', 1),
        ('@ko.tool(name="number.parse", key_scope="run")\ndef f(): ...', 1),
        ('@ko.tool(name="number.parse", key_scope="call")\ndef f(): ...', 0),
        ('ko.tool(name="number.parse", key_scope="call")(f)', 0),
        ("ko.block(role='ko.number.parse')(f)", 0),
        ("@ko.tool\nasync def parse(): ...", 1),
        ("ko.tool(parse)", 1),
        ('ko.tool(key_scope="run")(parse)', 1),
        ("async def f(ctx):\n    return await ctx.tool(parse, 1)", 0),
    ],
)
def test_a_pack_outside_the_integration_group_runs_each_tool_call_apart(
    source: str, reported: int
) -> None:
    found = list(checker.tool_scope_problems(PACK_FILE, ast.parse(source), "ko"))
    assert len(found) == reported
    assert all("key_scope='call'" in problem for problem in found)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (checker.CORE / "kernel" / "example.py", "import threading\n"),
        (checker.CORE / "kernel" / "effects" / "example.py", "from time import monotonic\n"),
        (checker.CORE / "ports" / "example.py", "import asyncio\n"),
        (checker.CORE / "kernel" / "example.py", "data = open('x').read()\n"),
    ],
)
def test_kernel_and_ports_stay_pure(path: Path, source: str) -> None:
    [reported] = checker.purity_problems(path, ast.parse(source))
    assert reported.endswith(checker.PURE_RULE)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (checker.CORE / "kernel" / "example.py", "from datetime import datetime\n"),
        (checker.CORE / "sdk" / "example.py", "import threading\n"),
        (checker.CORE / "_internal" / "assembly.py", "import tystio.agent.adapters.journal\n"),
        (checker.CORE / "_internal" / "runtime" / "x.py", "from tystio.agent import ports\n"),
    ],
)
def test_purity_leaves_other_imports_alone(path: Path, source: str) -> None:
    assert list(checker.purity_problems(path, ast.parse(source))) == []


@pytest.mark.parametrize(
    "source",
    [
        "import tystio.agent.adapters\n",
        "from tystio.agent.adapters.journal.memory import InMemoryJournal\n",
    ],
)
def test_the_runtime_imports_no_adapter(source: str) -> None:
    path = checker.CORE / "_internal" / "runtime" / "example.py"
    [reported] = checker.purity_problems(path, ast.parse(source))
    assert reported.endswith(checker.RUNTIME_RULE)


@pytest.mark.parametrize("part", ["adapters", "bridge", "ext"])
def test_an_adapter_does_not_import_the_run_engine(part: str) -> None:
    path = checker.CORE / part / "example.py"
    source = "from tystio.agent._internal.runtime.mediation import Kernel\n"
    [reported] = checker.purity_problems(path, ast.parse(source))
    assert reported.endswith(checker.ADAPTER_RULE)
    assert list(checker.purity_problems(path, ast.parse("import tystio.agent.platform\n"))) == []
