"""Find dead code with vulture over the core and the packs, and report only this repository's."""

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

import motif.agent
from workspace import ROOT, Rule, pyproject, rule_table

OWN_FOLDERS = ("tests", "scripts", "packs")
NAMED = re.compile(r"'([^']+)'")
NO_IGNORED_NAME = "__motif_no_ignored_name__"


def code_paths(root: Path = ROOT) -> list[str]:
    """The core's source here, or else the installed core, so names the core uses count as used."""
    core = "src" if (root / "src").is_dir() else str(Path(motif.agent.__file__).parent)
    return [core, *(folder for folder in OWN_FOLDERS if (root / folder).is_dir())]


def own_findings(report: str) -> list[str]:
    """Findings in this repository's code; the installed core is judged in its own repository."""
    own = {"src", *OWN_FOLDERS}
    found = []
    for line in report.splitlines():
        parts = Path(line.split(":")[0]).parts
        if parts and parts[0] in own:
            found.append(line)
    return found


def ignored_names(root: Path = ROOT) -> tuple[str, ...]:
    """The ``[tool.vulture] ignore_names`` of the root pyproject.toml."""
    return tuple(pyproject(root).get("tool", {}).get("vulture", {}).get("ignore_names", ()))


def finding_name(line: str) -> str | None:
    found = NAMED.search(line)
    return None if found is None else found.group(1)


def judged(findings: list[str], ignored: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """Findings no ignored name covers, and ignored names that cover no finding."""
    left: list[str] = []
    used: set[str] = set()
    for line in findings:
        name = finding_name(line)
        covering = [pattern for pattern in ignored if name and fnmatch.fnmatchcase(name, pattern)]
        used.update(covering)
        if not covering:
            left.append(line)
    stale = [
        f"pyproject.toml: [tool.vulture] ignore_names lists {pattern!r}, which no finding "
        "needs; remove it"
        for pattern in ignored
        if pattern not in used
    ]
    return left, stale


RULES = (
    Rule(
        "DEA101",
        "`src`(없으면 설치된 코어를 함께 읽음), `tests`, `scripts`, `packs`",
        "vulture가 이 저장소의 폴더에서 쓰이지 않는 함수·클래스·변수·속성을 찾음(확신도 60% "
        "이상, `ignore_decorators`·`ignore_names` 제외)",
    ),
    Rule(
        "DEA102",
        "vulture 실행",
        "vulture가 0이나 3이 아닌 종료 코드로 끝남",
    ),
    Rule(
        "DEA103",
        "`pyproject.toml`의 `[tool.vulture] ignore_names`",
        "이 저장소 폴더의 어떤 발견에도 해당하지 않는 이름이 있음",
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the rule table of CONTRIBUTING.ko.md section 14 and exit",
    )
    options = parser.parse_args(argv)
    if options.table:
        print(rule_table(RULES))
        return 0
    command = [
        sys.executable,
        "-m",
        "vulture",
        *code_paths(),
        "--ignore-names",
        NO_IGNORED_NAME,
    ]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode not in (0, 3):
        print(f"FAIL vulture: {result.stderr.strip()}", file=sys.stderr)
        return 1
    found, stale = judged(own_findings(result.stdout), ignored_names())
    found += stale
    for finding in found:
        print(f"FAIL {finding}", file=sys.stderr)
    if not found:
        print("ok  no dead code in this repository, judged with the core present")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
