"""Find dead code with vulture over the core and the packs, and report only this repository's."""

import argparse
import subprocess
import sys
from pathlib import Path

import tystio.agent
from workspace import ROOT, Rule, rule_table

OWN_FOLDERS = ("tests", "scripts", "packs")


def code_paths(root: Path = ROOT) -> list[str]:
    """The core's source here, or else the installed core, so names the core uses count as used."""
    core = "src" if (root / "src").is_dir() else str(Path(tystio.agent.__file__).parent)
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
    command = [sys.executable, "-m", "vulture", *code_paths()]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode not in (0, 3):
        print(f"FAIL vulture: {result.stderr.strip()}", file=sys.stderr)
        return 1
    found = own_findings(result.stdout)
    for finding in found:
        print(f"FAIL {finding}", file=sys.stderr)
    if not found:
        print("ok  no dead code in this repository, judged with the core present")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
