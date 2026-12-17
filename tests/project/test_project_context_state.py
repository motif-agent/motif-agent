import re
from pathlib import Path

from motif.agent.sdk.execution.context import _STATE_LIFETIMES

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src" / "motif" / "agent"
OWNERS = frozenset(
    {
        SOURCE / "sdk" / "execution" / "context.py",
        SOURCE / "sdk" / "execution" / "_internals.py",
    }
)
STATE_NAMES = "|".join(map(re.escape, _STATE_LIFETIMES))
FOREIGN_READ = re.compile(
    rf"(?:(?<![\w.])(?!(?:self|cls)\.(?:{STATE_NAMES})\b)\w+(?:\.\w+)*|\))\.(?:{STATE_NAMES})\b"
)


def foreign_reads() -> list[str]:
    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        if path in OWNERS:
            continue
        for number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
            if FOREIGN_READ.search(line):
                found.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    return found


def test_only_the_context_and_its_internals_module_touch_context_state() -> None:
    assert foreign_reads() == []


def test_the_check_sees_a_foreign_read() -> None:
    assert FOREIGN_READ.search("    depth = child._run.delegations.depth")
    assert FOREIGN_READ.search("    scoped._annotations = {}")
    assert FOREIGN_READ.search("    self._ctx._invocation.stack")
    assert FOREIGN_READ.search("    runtime = _run_context(ctx)._runtime")
    assert not FOREIGN_READ.search("    self._runtime = runtime")
    assert not FOREIGN_READ.search("    run_scope_of(child).delegations.depth = 1")
