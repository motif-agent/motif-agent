import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

import workspace
from motif.agent.app.pack import Pack
from motif.agent.blocks import pii
from motif.agent.sdk.profile import Profile, Setting

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_naming", ROOT / "scripts" / "check_naming.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main([]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("part", "problem"),
    [
        ("parse_number", "without underscores"),
        ("doc", "write 'document'"),
        ("calc", "write 'calculate'"),
        ("finance2", "not a standard name"),
        ("v2", "not a standard name"),
    ],
)
def test_a_part_outside_the_rules_is_reported(part: str, problem: str) -> None:
    [reported] = checker.part_problems(part)
    assert problem in reported


@pytest.mark.parametrize("part", ["iso20022", "iso8583", "sha256", "utf8", "hwpx", "ko"])
def test_standard_names_with_digits_pass(part: str) -> None:
    assert list(checker.part_problems(part)) == []


def test_a_name_must_end_in_an_approved_verb() -> None:
    assert checker.name_problems("ko.number.parse") == []
    assert checker.name_problems("guardrail", nouns=frozenset({"guardrail"})) == []
    assert checker.name_problems("finance.repayment") == [
        "finance.repayment: 'repayment' is not an approved verb"
    ]
    [refused] = checker.name_problems("ko.parse_number")
    assert refused.startswith("ko.parse_number: sdk/naming.py: name: 'parse_number'")


def test_public_paths_are_checked_and_private_ones_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = tmp_path / "packs" / "fin"
    pack.mkdir(parents=True)
    for name in ("__init__.py", "number.py", "parse_amount.py", "_day_count.py"):
        (pack / name).write_text("", "utf-8")
    monkeypatch.setattr(checker, "SOURCE", tmp_path)
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    assert checker.path_problems(["packs"]) == [
        "motif.packs.fin.parse_amount: 'parse_amount' is not lowercase letters and digits "
        "without underscores",
        "motif.packs.fin: 'fin' is an abbreviation; write 'finance'",
    ]


def reserve(monkeypatch: pytest.MonkeyPatch, *parts: str) -> None:
    digests = frozenset(hashlib.sha256(part.encode()).hexdigest() for part in parts)
    monkeypatch.setattr(checker, "RESERVED_DIGESTS", digests)


def test_reserved_words_are_kept_only_as_digests() -> None:
    assert checker.RESERVED_DIGESTS
    assert all(len(digest) == 64 for digest in checker.RESERVED_DIGESTS)


def test_a_reserved_word_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    reserve(monkeypatch, "sample")
    assert list(checker.part_problems("sample")) == [
        "'sample' is a reserved word; name what it does"
    ]
    assert list(checker.part_problems("number")) == []


def test_underscored_paths_are_reported_under_the_standard_blocks_and_packs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for folder in ("agent/blocks/mask_pii", "packs/demo/mask_pii"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "__init__.py").write_text("", "utf-8")
    monkeypatch.setattr(checker, "SOURCE", tmp_path)
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    assert checker.path_problems(["agent/blocks", "packs"]) == [
        "motif.agent.blocks.mask_pii: 'mask_pii' is not lowercase letters and digits "
        "without underscores",
        "motif.packs.demo.mask_pii: 'mask_pii' is not lowercase letters and digits "
        "without underscores",
    ]


async def parse_text(text: str) -> str:
    return text


def test_pack_tool_ids_and_block_roles_follow_the_part_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reserve(monkeypatch, "sample")
    pack = Pack("acme", group="domain")
    pack.tool(name="sample.parse")(parse_text)
    pack.tool(name="text.parse")(parse_text)
    pack.block(role="acme.calc.parse")(parse_text)
    assert checker.declared_problems(pack) == [
        "tool acme.sample.parse: 'sample' is a reserved word; name what it does",
        "block acme.calc.parse: 'calc' is an abbreviation; write 'calculate'",
    ]


def test_profile_and_setting_names_follow_the_part_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reserve(monkeypatch, "sample")
    module = ModuleType("demo")
    module.rate = Setting("acmecheck.sample")  # type: ignore[attr-defined]
    module.profile = Profile("demo", {module.rate: 1})  # type: ignore[attr-defined]
    module.fine = Setting("acmecheck.rate")  # type: ignore[attr-defined]
    assert checker.profile_problems(module) == [
        "demo.rate: setting acmecheck.sample: 'sample' is a reserved word; name what it does",
        "demo.profile: setting acmecheck.sample: 'sample' is a reserved word; name what it does",
    ]


def find_things() -> None:
    return None


def parse() -> None:
    return None


def test_exported_functions_are_one_approved_verb() -> None:
    module = ModuleType("demo")
    module.find_things = find_things  # type: ignore[attr-defined]
    module.parse = parse  # type: ignore[attr-defined]
    module.Pack = Pack  # type: ignore[attr-defined]
    module.unlisted = find_things  # type: ignore[attr-defined]
    module.__all__ = ["Pack", "find_things", "parse"]  # type: ignore[attr-defined]
    assert checker.function_problems(module) == [
        "demo.find_things: an exported function is named by one approved verb"
    ]
    assert checker.function_problems(module, frozenset({"find_things"})) == []


def test_the_block_packages_export_only_verbs_as_functions() -> None:
    assert "motif.agent.blocks.pii" in checker.block_modules()
    assert "motif.agent.blocks.normalize" in checker.block_modules()
    assert checker.export_problems(checker.block_modules()) == []
    assert "detect" in pii.__all__


def guardrail() -> None:
    return None


def test_a_one_word_block_package_exporting_a_non_verb_function_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget = ModuleType("motif.agent.blocks.widget")
    widget.find_things = find_things  # type: ignore[attr-defined]
    widget.parse = parse  # type: ignore[attr-defined]
    widget.__all__ = ["find_things", "parse"]  # type: ignore[attr-defined]
    noun = ModuleType("motif.agent.blocks.guardrail")
    noun.guardrail = guardrail  # type: ignore[attr-defined]
    noun.__all__ = ["guardrail"]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, widget.__name__, widget)
    monkeypatch.setitem(sys.modules, noun.__name__, noun)
    monkeypatch.setattr(checker, "standard_names", lambda: frozenset({"widget", "guardrail"}))
    assert checker.block_modules() == ("motif.agent.blocks.guardrail", "motif.agent.blocks.widget")
    assert checker.export_problems(checker.block_modules()) == [
        "motif.agent.blocks.widget.find_things: an exported function is named by one approved verb"
    ]


def test_the_noun_block_is_allowed_only_in_block_packages() -> None:
    module = ModuleType("demo")
    module.guardrail = guardrail  # type: ignore[attr-defined]
    module.__all__ = ["guardrail"]  # type: ignore[attr-defined]
    assert checker.function_problems(module, nouns=frozenset(checker.NOUN_BLOCKS)) == []
    assert checker.function_problems(module) == [
        "demo.guardrail: an exported function is named by one approved verb"
    ]


def test_every_contract_module_is_checked() -> None:
    modules = checker.contract_modules()
    assert {"motif.agent.contracts", "motif.agent.contracts.money"} <= set(modules)
    assert not any("._" in module for module in modules)
    assert checker.export_problems(modules) == []


def test_stale_and_unchecked_exemptions_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    exempt = {
        **checker.EXEMPT_FUNCTIONS,
        "motif.agent.blocks.pii": checker.Exempt(frozenset({"find_pii"}), "removed"),
        "motif.agent.blocks.gone": checker.Exempt(frozenset({"x"}), "gone"),
    }
    monkeypatch.setattr(checker, "EXEMPT_FUNCTIONS", exempt)
    monkeypatch.setattr(checker, "pack_modules", lambda: ())
    assert checker.export_problems() == [
        "motif.agent.blocks.gone: is exempt but not checked",
        "motif.agent.blocks.pii.find_pii: is exempt but is not an exported function",
    ]


def test_failures_are_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "export_problems", lambda: ["demo.find: bad"])
    assert checker.main(["--no-packs"]) == 1
    assert "FAIL demo.find: bad" in capsys.readouterr().err


def test_a_pack_sits_in_the_folder_of_its_group(tmp_path: Path) -> None:
    project = workspace.PackProject(tmp_path / "packs" / "language" / "acme")
    assert checker.placement_problems(Pack("acme", group="language"), project) == []
    assert checker.placement_problems(Pack("acme", group="domain"), None) == []
    assert checker.placement_problems(Pack("acme", group="domain"), project) == [
        "lives in packs/language/ but its group is 'domain'"
    ]


def test_a_pack_project_that_is_not_installed_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "packs" / "domain" / "acme"
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text("", "utf-8")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "find_packs", lambda: ())
    assert checker.pack_problems() == (
        0,
        ["pack acme: packs/domain/acme is not installed; run uv sync"],
    )


def test_language_and_locale_packs_are_named_by_their_codes() -> None:
    assert checker.group_problems(Pack("ko", group="language", languages=["ko"])) == []
    assert checker.group_problems(Pack("kr", group="locale", locales=["KR"])) == []
    assert checker.group_problems(Pack("korean", group="language", languages=["ko"])) == [
        "a language pack is named by its ISO 639-1 code and lists it in languages"
    ]
    assert checker.group_problems(Pack("jp", group="locale", locales=["KR"])) == [
        "a locale pack is named by its ISO 3166-1 code and lists it in locales"
    ]


def test_a_locale_pack_only_identifies_and_writes() -> None:
    pack = Pack("kr", group="locale", locales=["KR"])
    pack.tool(name="identifier.validate")(parse_text)
    pack.tool(name="income.calculate")(parse_text)
    assert checker.group_problems(pack) == [
        "tool kr.income.calculate: a locale pack identifies and writes things; "
        "'calculate' decides, so it belongs in a domain pack"
    ]


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("calculate", ["calculate"]),
        ("_row_problems", ["row", "problems"]),
        ("MONTHS_PER_YEAR", ["months", "per", "year"]),
        ("ParsedNumber", ["parsed", "number"]),
        ("HTTPReply", ["http", "reply"]),
    ],
)
def test_identifiers_split_into_words(name: str, words: list[str]) -> None:
    assert checker.identifier_words(name) == words


def write_pack(root: Path, group: str, files: dict[str, str]) -> Path:
    project = root / "packs" / group / "acme"
    source = project / "src" / "motif" / "packs" / "acme"
    source.mkdir(parents=True)
    (project / "pyproject.toml").write_text("", "utf-8")
    for name, text in files.items():
        (source / name).write_text(text, "utf-8")
    return source


def test_long_abbreviated_and_avoided_identifiers_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    glossary = (
        "from types import MappingProxyType\n\n"
        'TERMS = MappingProxyType({"주민등록번호": "resident", "숫자": "number"})\n'
        'AVOID = MappingProxyType({"rrn": "resident"})\n'
    )
    code = "def check_rrn(idx):\n    months_and_a_half = idx\n    return months_and_a_half\n"
    write_pack(tmp_path, "locale", {"glossary.py": glossary, "number.py": code})
    found = [problem.split(": ", 2)[1:] for problem in checker.source_problems()]
    assert found == [
        ["check_rrn", "the glossary names this 'resident', not 'rrn'"],
        ["idx", "'idx' is an abbreviation; write 'index'"],
        ["months_and_a_half", "4 words; the pack, module and verb carry the rest"],
    ]


def test_a_locale_domain_or_governance_pack_needs_a_glossary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    write_pack(tmp_path, "domain", {"rates.py": "RATE = 1\n"})
    assert checker.source_problems() == ["pack acme: a domain pack keeps its terms in glossary.py"]


def test_a_language_pack_needs_no_glossary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    write_pack(tmp_path, "language", {"number.py": "def parse(text):\n    return text\n"})
    assert checker.source_problems() == []


def test_a_glossary_table_is_read_without_importing_it(tmp_path: Path) -> None:
    path = tmp_path / "glossary.py"
    path.write_text('AVOID = {"tel": "phone"}\nOTHER = 1\n', "utf-8")
    assert checker.glossary_table(path, "AVOID") == {"tel": "phone"}
    assert checker.glossary_table(path, "TERMS") == {}


def test_an_annotated_glossary_table_like_the_generated_one_is_read(tmp_path: Path) -> None:
    path = tmp_path / "glossary.py"
    path.write_text(
        "from types import MappingProxyType\n"
        'AVOID: MappingProxyType[str, str] = MappingProxyType({"tel": "phone"})\n',
        "utf-8",
    )
    assert checker.glossary_table(path, "AVOID") == {"tel": "phone"}


def test_each_topic_of_a_glossary_pack_names_its_source_term(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    glossary = 'TERMS = {"전화번호": "phone"}\nAVOID = {}\n'
    files = {"glossary.py": glossary, "phone.py": "", "postal.py": "", "identifier.py": ""}
    write_pack(tmp_path, "locale", {**files, "_tools.py": "", "patterns.py": ""})
    assert checker.source_problems() == [
        "pack acme: topic 'postal' has no source-language term in glossary.py TERMS"
    ]
