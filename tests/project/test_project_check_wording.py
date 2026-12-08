import hashlib
import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_wording", ROOT / "scripts" / "check_wording.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def known(*phrases: str) -> frozenset[str]:
    return frozenset(hashlib.sha256(phrase.encode()).hexdigest() for phrase in phrases)


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main([]) == 0
    assert capsys.readouterr().err == ""


def test_the_phrases_are_kept_only_as_digests() -> None:
    found = checker.digests()
    assert found
    assert all(len(digest) == 64 and int(digest, 16) >= 0 for digest in found)


@pytest.mark.parametrize(
    ("line", "flagged"),
    [
        ("A Sample Plan for everyone", True),
        ("the sample is small", False),
        ("견본으로 드립니다", True),
        ("견 본", False),
    ],
)
def test_words_pairs_of_words_and_hangul_runs_are_matched(line: str, flagged: bool) -> None:
    assert checker.flagged(line, known("sample plan", "견본")) is flagged


def test_a_match_names_the_place_but_not_the_phrase() -> None:
    reported = list(checker.text_problems("README.md", "fine\nsample plan\n", known("sample plan")))
    assert reported == [f"README.md:2: {checker.MESSAGE}"]
    assert "sample" not in reported[0]


def test_only_text_files_outside_the_license_are_read(tmp_path: Path) -> None:
    for name in ("notes.md", "LICENSE", "image.png", "uv.lock"):
        (tmp_path / name).write_text("sample plan\n", "utf-8")
    paths = sorted(tmp_path.iterdir())
    assert checker.file_problems(paths, tmp_path, known("sample plan")) == [
        f"notes.md:1: {checker.MESSAGE}"
    ]


def git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True)


def test_commit_messages_in_a_range_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(tmp_path, "init", "-q")
    for message in ("Start", "Add a sample plan"):
        git(
            tmp_path,
            "-c",
            "user.name=a",
            "-c",
            "user.email=a@b.c",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            message,
        )
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    [reported] = checker.commit_problems("HEAD~1..HEAD", known("sample plan"))
    assert reported.startswith("commit ") and reported.endswith(f":1: {checker.MESSAGE}")


def test_text_from_the_environment_is_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "digests", lambda: known("sample plan"))
    monkeypatch.setattr(checker, "tracked_files", lambda root: [])
    monkeypatch.setenv("PULL_TEXT", "Title\n\nA sample plan")
    assert checker.main(["--env", "PULL_TEXT"]) == 1
    assert f"$PULL_TEXT:3: {checker.MESSAGE}" in capsys.readouterr().err
