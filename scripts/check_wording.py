"""Check that public text describes what the code does, not how it is offered."""

import argparse
import hashlib
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from workspace import Rule, rule_table

ROOT = Path(__file__).resolve().parents[1]
DIGESTS = Path(__file__).with_name("wording.sha256")
SUFFIXES = frozenset({".py", ".md", ".toml", ".yml", ".yaml", ".txt", ".json"})
SKIPPED = frozenset({"LICENSE", "uv.lock"})
LATIN = re.compile(r"[a-z0-9]+")
HANGUL = re.compile(r"[가-힣]+")
SHORTEST, LONGEST = 2, 4
MESSAGE = "a phrase about how the product is offered; describe what the code does"


def digests(path: Path = DIGESTS) -> frozenset[str]:
    return frozenset(path.read_text(encoding="utf-8").split())


def phrases(line: str) -> Iterator[str]:
    lowered = line.lower()
    words = LATIN.findall(lowered)
    yield from words
    yield from (f"{first} {second}" for first, second in zip(words, words[1:], strict=False))
    for run in HANGUL.findall(lowered):
        for start in range(len(run)):
            for stop in range(start + SHORTEST, min(len(run), start + LONGEST) + 1):
                yield run[start:stop]


def flagged(line: str, known: frozenset[str]) -> bool:
    return any(hashlib.sha256(phrase.encode()).hexdigest() in known for phrase in phrases(line))


def text_problems(name: str, text: str, known: frozenset[str]) -> Iterator[str]:
    for number, line in enumerate(text.splitlines(), start=1):
        if flagged(line, known):
            yield f"{name}:{number}: {MESSAGE}"


def tracked_files(root: Path) -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    return [root / name for name in listed if name]


def checked(paths: Iterable[Path]) -> Iterator[Path]:
    for path in paths:
        if path.name not in SKIPPED and path.suffix in SUFFIXES and path != DIGESTS:
            yield path


def file_problems(paths: Iterable[Path], root: Path, known: frozenset[str]) -> list[str]:
    found: list[str] = []
    for path in checked(paths):
        text = path.read_text(encoding="utf-8", errors="replace")
        found += text_problems(path.relative_to(root).as_posix(), text, known)
    return found


def commit_problems(revisions: str, known: frozenset[str]) -> list[str]:
    log = subprocess.run(
        ["git", "log", "--format=%H%n%B%x00", revisions],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    found: list[str] = []
    for entry in filter(str.strip, log.split("\0")):
        commit, _, message = entry.strip().partition("\n")
        found += text_problems(f"commit {commit[:12]}", message, known)
    return found


RULES = (
    Rule(
        "WRD101",
        "`git ls-files`의 `.py`, `.md`, `.toml`, `.yml`, `.yaml`, `.txt`, `.json`(`LICENSE`, "
        "`uv.lock`, `wording.sha256` 제외)",
        "줄에 `scripts/wording.sha256`에 있는 표현이 있음",
    ),
    Rule(
        "WRD102",
        "`--commits`로 준 커밋 메시지, `--env`로 준 글(CI에서는 PR의 커밋 메시지와 제목·설명)",
        "`scripts/wording.sha256`에 있는 표현이 있음",
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commits", help="also check the messages of a revision range")
    parser.add_argument("--env", help="also check the text in this environment variable")
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the rule table of CONTRIBUTING.ko.md section 14 and exit",
    )
    options = parser.parse_args(argv)
    if options.table:
        print(rule_table(RULES))
        return 0
    known = digests()
    failures = file_problems(tracked_files(ROOT), ROOT, known)
    if options.commits:
        failures += commit_problems(options.commits, known)
    if options.env:
        failures += text_problems(f"${options.env}", os.environ.get(options.env, ""), known)
    if not failures:
        print("ok  public text describes what the code does")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
