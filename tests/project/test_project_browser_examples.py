import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import build_browser_examples

ROOT = Path(__file__).resolve().parents[2]
BROWSER = ROOT / "examples" / "browser"
GUIDES = ("README.md", "README.ko.md")
FETCHED = re.compile(r"""["'`]([\w/.-]+\.(?:json|js|html))["'`]""")


def example(name: str) -> ModuleType:
    module_name = build_browser_examples.APP_MODULES[name]
    spec = importlib.util.spec_from_file_location(module_name, BROWSER / name / f"{module_name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def flight() -> ModuleType:
    return example("flight_claim")


@pytest.fixture(scope="module")
def yearend() -> ModuleType:
    return example("yearend")


def codes(row: dict[str, Any]) -> list[str]:
    return [diagnostic["code"] for diagnostic in row["diagnostics"]]


async def test_the_sample_flight_is_owed_400_euros_and_gets_a_letter(flight: ModuleType) -> None:
    out = await flight.run(flight.SAMPLE)
    assert "error" not in out
    assert out["claim"]["decision"] == "release"
    assert out["claim"]["value"]["regime"] == "EU261"
    assert out["claim"]["value"]["amount"] == 400
    assert out["letter"]["decision"] == "release"
    assert "€400" in out["letter"]["value"]["text"]


async def test_a_delay_under_three_hours_is_released_with_nothing_owed(flight: ModuleType) -> None:
    out = await flight.run({**flight.SAMPLE, "arrival_delay_minutes": 179})
    assert out["claim"]["decision"] == "release"
    assert out["claim"]["value"]["amount"] == 0
    assert out["letter"] is None


@pytest.mark.parametrize(
    ("bug", "claim", "letter", "code"),
    [
        ("overclaim", "block", None, "amount_mismatch"),
        ("cite", "block", None, "quote_mismatch"),
        ("letter", "release", "block", "letter_amount"),
    ],
)
async def test_a_tampered_flight_answer_is_blocked(
    flight: ModuleType, bug: str, claim: str, letter: str | None, code: str
) -> None:
    out = await flight.run(flight.SAMPLE, [bug])
    assert out["claim"]["decision"] == claim
    if letter is None:
        assert out["letter"] is None
        assert code in codes(out["claim"])
    else:
        assert out["letter"]["decision"] == letter
        assert code in codes(out["letter"])


async def test_the_sample_worker_saves_the_recomputed_tax(yearend: ModuleType) -> None:
    out = await yearend.run(yearend.SAMPLE)
    found = {
        row["finding"]["id"]: (row["decision"], row["finding"]["amount"]) for row in out["findings"]
    }
    assert found == {
        "rent": ("release", 1_020_000),
        "medical": ("release", 99_000),
        "pension": ("release", 450_000),
        "dependents": ("release", 225_000),
    }
    assert out["summary"]["saved"] == 1_794_000
    assert out["summary"]["saved_with_local"] == 1_973_400


@pytest.mark.parametrize(
    ("bug", "item", "code"),
    [
        ("rate", "rent", "amount_mismatch"),
        ("cite", "medical", "quote_mismatch"),
        ("pii", "pension", "rrn_exposed"),
    ],
)
async def test_a_tampered_finding_alone_is_blocked_and_left_out_of_the_total(
    yearend: ModuleType, bug: str, item: str, code: str
) -> None:
    out = await yearend.run(yearend.SAMPLE, [bug])
    blocked = [row for row in out["findings"] if row["decision"] != "release"]
    assert [row["finding"]["id"] for row in blocked] == [item]
    assert code in codes(blocked[0])
    assert out["summary"]["saved"] < 1_794_000


async def test_the_viewer_run_panel_runs_each_agent(
    flight: ModuleType, yearend: ModuleType
) -> None:
    claim = await flight.run_agent("flight_claim", {"trip": flight.SAMPLE}, engine="rules")
    found = await yearend.run_agent("find_deductions", {"profile": yearend.SAMPLE}, engine="rules")
    assert (claim["response"]["status"], claim["response"]["outcome"]) == ("ok", "release")
    assert (found["response"]["status"], found["response"]["outcome"]) == ("ok", "release")


@pytest.mark.parametrize("name", sorted(build_browser_examples.APP_MODULES))
def test_a_built_page_bundles_this_release_and_every_file_it_fetches(name: str) -> None:
    files = build_browser_examples.built_files(name)
    bundled = json.loads(files["tystio_src.json"])
    source = (ROOT / "src" / "tystio" / "agent" / "sdk" / "__init__.py").read_text(encoding="utf-8")
    assert bundled["tystio/agent/sdk/__init__.py"] == source
    assert "tystio/viewer/__init__.py" in bundled
    fetched = set(FETCHED.findall(files["index.html"] + files["devtools.js"]))
    served = {*files, "pyodide/pyodide.js", "pyodide/stdlib_zip.js", "pyodide/python_stdlib.json"}
    assert "tystio_src.json" in fetched
    assert fetched <= served


@pytest.mark.parametrize("name", sorted(build_browser_examples.APP_MODULES))
def test_a_built_manifest_points_at_real_files_and_names_the_release(name: str) -> None:
    manifest = json.loads(build_browser_examples.built_files(name)["manifest.json"])
    assert manifest["version"] == build_browser_examples.project_version()
    assert manifest["policy"]["required_dimensions"]
    for node in manifest["nodes"]:
        assert (ROOT / node["location"]["file"]).is_file()


@pytest.mark.parametrize("name", sorted(build_browser_examples.APP_MODULES))
def test_a_page_links_to_its_code_and_has_a_readme_in_both_languages(name: str) -> None:
    page = (BROWSER / name / "index.html").read_text(encoding="utf-8")
    assert f"github.com/motif-agent/motif-agent/tree/main/examples/browser/{name}" in page
    readmes = [(BROWSER / name / readme).read_text(encoding="utf-8") for readme in GUIDES]
    links = {
        link for text in readmes for link in re.findall(r"https://claude\.ai/artifact/\w+", text)
    }
    assert len(links) == 1
