"""Find dead code with vulture over the core and the packs, and report only this repository's."""

import subprocess
import sys
from pathlib import Path

import motif.agent
from workspace import ROOT

OWN_FOLDERS = ("tests", "scripts", "packs")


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


def main() -> int:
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
