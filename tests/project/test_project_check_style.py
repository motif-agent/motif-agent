import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_style", ROOT / "scripts" / "check_style.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def rooted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "SOURCE", tmp_path / "src" / "motif")
    return tmp_path


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main() == 0
    assert capsys.readouterr().err == ""


def test_comments_are_refused_but_tool_directives_pass(rooted: Path) -> None:
    path = write(
        rooted,
        "a.py",
        "x = 1  # why\n# note\ny: int = 2  # type: ignore[misc]\nz = 3  # noqa: E501\n",
    )
    assert [problem.split(": ")[0] for problem in checker.comment_problems(path)] == [
        "a.py:1",
        "a.py:2",
    ]


@pytest.mark.parametrize(
    "comment",
    [
        "# Why: a crash after this write must read as possibly executed",
        "    # Why: the anchor trails the log by at most one record",
    ],
)
def test_a_why_comment_passes(rooted: Path, comment: str) -> None:
    path = write(rooted, "a.py", f"x = 1\n{comment}\ny = 2  {comment.strip()}\n")
    assert list(checker.comment_problems(path)) == []


def test_a_why_comment_continues_on_the_comment_lines_right_below(rooted: Path) -> None:
    path = write(
        rooted,
        "a.py",
        "# Why: the first line\n"
        "# and the second line\n"
        "#   indented on\n"
        "x = 1\n"
        "# a stray note\n"
        "y = 2  # Why: trailing\n"
        "# is not continued\n"
        "# Why: one\n"
        "\n"
        "# after a blank line\n",
    )
    assert [problem.split(": ")[0] for problem in checker.comment_problems(path)] == [
        "a.py:3",
        "a.py:5",
        "a.py:7",
        "a.py:10",
    ]


@pytest.mark.parametrize(
    "comment",
    ["# why: lower case", "# Why:no space", "# Why: ", "# Why", "# Reason: other word", "#Why: x"],
)
def test_a_comment_that_is_not_an_exact_why_is_refused(rooted: Path, comment: str) -> None:
    path = write(rooted, "a.py", f"x = 1  {comment}\n")
    [reported] = checker.comment_problems(path)
    assert reported.startswith("a.py:1: a comment") and "'# Why: ...'" in reported


def test_docstrings_are_one_line_except_tool_descriptions(rooted: Path) -> None:
    body = '"""One line."""\n\n\ndef f() -> None:\n    """Two\n\n    lines."""\n'
    assert len(list(checker.docstring_problems(write(rooted, "m.py", body)))) == 1
    assert list(checker.docstring_problems(write(rooted, "_tools.py", body))) == []


def test_error_messages_start_with_a_module_path(rooted: Path) -> None:
    path = write(
        rooted,
        "packs/domain/demo/src/motif/packs/demo/rate.py",
        'MODULE = "packs/demo/rate.py"\n'
        "def a(x):\n"
        '    raise ValueError(f"{MODULE}: x: bad")\n'
        "def b(x):\n"
        '    raise ValueError("packs/demo/rate.py: x: bad")\n'
        "def c(x):\n"
        '    raise ValueError("blocks/other.py: x: bad")\n'
        "def d(x):\n"
        '    raise ValueError("x is bad")\n'
        "def e(x):\n"
        '    raise ValueError(f"{x} is bad")\n'
        "def f(x):\n"
        "    raise ValueError(x)\n",
    )
    known = frozenset({"packs/demo/rate.py", "blocks/other.py"})
    found = list(checker.message_problems(path, known))
    assert [problem.split(": ")[0] for problem in found] == [
        "packs/domain/demo/src/motif/packs/demo/rate.py:9",
        "packs/domain/demo/src/motif/packs/demo/rate.py:11",
    ]
    assert "packs/demo/rate.py" not in checker.module_paths()
    write(rooted, "packs/domain/demo/pyproject.toml", "")
    assert "packs/demo/rate.py" in checker.module_paths()


def test_packs_take_no_float(rooted: Path) -> None:
    path = write(
        rooted, "packs/domain/demo/src/motif/packs/demo/rate.py", "def d(x):\n    return float(x)\n"
    )
    assert "float() in a pack" in next(iter(checker.pack_problems(path)))


def test_packs_match_ascii_digits_not_every_script(rooted: Path) -> None:
    loose = write(rooted, "packs/language/demo/src/motif/packs/demo/a.py", 'X = r"\\d+"\n')
    inner = write(rooted, "packs/language/demo/src/motif/packs/demo/b.py", 'X = rf"[{1}\\d]"\n')
    ascii_only = write(rooted, "packs/language/demo/src/motif/packs/demo/c.py", 'X = r"[0-9]+"\n')
    assert "\\d in a pack" in next(iter(checker.pack_problems(loose)))
    assert "\\d in a pack" in next(iter(checker.pack_problems(inner)))
    assert list(checker.pack_problems(ascii_only)) == []


def test_json_is_read_only_through_the_digest_module(rooted: Path) -> None:
    owner = write(rooted, "src/motif/agent/core/digest.py", "json.loads(x)\n")
    loose = write(rooted, "src/motif/agent/ext/x.py", "json.loads(x)\n")
    reply = write(rooted, "packs/integration/demo/src/motif/packs/demo/h.py", "reply.json()\n")
    decoder = write(rooted, "src/motif/agent/blocks/y.py", "d = json.JSONDecoder()\n")
    writing = write(rooted, "src/motif/agent/blocks/z.py", "json.dumps(x)\n")
    assert list(checker.json_problems(owner)) == []
    assert list(checker.json_problems(writing)) == []
    for path in (loose, reply, decoder):
        assert "motif.agent.core.digest" in next(iter(checker.json_problems(path)))


def test_identifiers_are_made_only_where_they_are_owned(rooted: Path) -> None:
    owner = write(rooted, "src/motif/agent/core/runs/ids.py", "uuid.uuid4().hex\n")
    loose = write(rooted, "src/motif/agent/ext/x.py", "token = uuid.uuid4().hex\n")
    bare = write(rooted, "packs/integration/demo/src/motif/packs/demo/h.py", "uuid4()\n")
    assert list(checker.id_problems(owner)) == []
    for path in (loose, bare):
        assert "core.runs.ids.new_id" in next(iter(checker.id_problems(path)))


def test_a_module_writes_its_own_path_through_module(rooted: Path) -> None:
    typed = write(
        rooted, "src/motif/agent/ext/x.py", 'raise ValueError(f"ext/x.py: value: {v} is wrong")\n'
    )
    named = write(
        rooted,
        "src/motif/agent/ext/y.py",
        'MODULE = "ext/y.py"\nraise ValueError(f"{MODULE}: value: wrong")\n',
    )
    assert "as {MODULE}" in next(iter(checker.own_path_problems(typed)))
    assert list(checker.own_path_problems(named)) == []


def test_a_noqa_in_the_core_or_a_pack_gives_its_reason(rooted: Path) -> None:
    bare = write(rooted, "src/motif/agent/ext/x.py", "except Exception:  # noqa: BLE001\n")
    told = write(rooted, "src/motif/agent/ext/y.py", "except Exception:  # noqa: BLE001 -- why\n")
    assert "needs a reason" in next(iter(checker.noqa_problems(bare)))
    assert list(checker.noqa_problems(told)) == []


def test_the_clock_is_read_only_where_it_is_owned(rooted: Path) -> None:
    owned = write(rooted, "src/motif/agent/core/runs/clock.py", "datetime.now(UTC)\n")
    stray = write(rooted, "src/motif/agent/blocks/x.py", "today = date.today()\n")
    former = write(rooted, "src/motif/agent/sdk/execution/runtime.py", "datetime.now(UTC)\n")
    assert list(checker.clock_problems(owned)) == []
    assert "injected clock" in next(iter(checker.clock_problems(stray)))
    assert "injected clock" in next(iter(checker.clock_problems(former)))


def test_test_files_are_named_after_their_folder(rooted: Path) -> None:
    good = write(rooted, "tests/app/test_app_http.py", "")
    bad = write(rooted, "tests/app/test_http.py", "")
    top = write(rooted, "tests/test_top.py", "")
    assert list(checker.test_name_problems(good)) == []
    assert list(checker.test_name_problems(top)) == []
    assert "are named test_app_<topic>.py" in next(iter(checker.test_name_problems(bad)))


def test_pack_test_files_are_named_after_their_pack(rooted: Path) -> None:
    good = write(rooted, "packs/language/ko/tests/test_ko_number.py", "")
    bad = write(rooted, "packs/language/ko/tests/test_number.py", "")
    helper = write(rooted, "packs/language/ko/tests/samples.py", "")
    assert list(checker.test_name_problems(good)) == []
    assert list(checker.test_name_problems(helper)) == []
    [reported] = checker.test_name_problems(bad)
    assert reported == (
        "packs/language/ko/tests/test_number.py: tests of the pack ko are named test_ko_<topic>.py"
    )


def test_long_pack_modules_and_tool_files_are_warned_about(rooted: Path) -> None:
    source = "packs/domain/demo/src/motif/packs/demo"
    write(rooted, "packs/domain/demo/pyproject.toml", "")
    write(rooted, f"{source}/rate.py", "x = 1\n" * 301)
    write(rooted, f"{source}/short.py", "x = 1\n" * 300)
    write(rooted, f"{source}/_tools.py", "x = 1\n" * 151)
    write(rooted, f"{source}/area/_tools.py", "x = 1\n" * 150)
    assert checker.warnings() == [
        f"{source}/_tools.py: 151 lines of tool wrappers (over 150); "
        "keep each tool a thin call into its topic module",
        f"{source}/rate.py: 301 lines (over 300); consider splitting the topic",
    ]


def test_a_pack_folder_with_many_kinds_of_entries_is_warned_about(rooted: Path) -> None:
    source = "packs/domain/demo/src/motif/packs/demo"
    write(rooted, "packs/domain/demo/pyproject.toml", "")
    for name in ("a", "b", "c", "d", "e", "f", "_g"):
        write(rooted, f"{source}/{name}.py", "")
    for number in range(12):
        write(rooted, f"{source}/rates/rate_{number}.py", "")
    write(rooted, f"{source}/py.typed", "")
    write(rooted, f"{source}/__init__.py", "")
    assert checker.warnings() == []
    write(rooted, f"{source}/area/__init__.py", "")
    assert checker.warnings() == [
        f"{source}: 9 different modules and folders (over 8); consider grouping them into areas"
    ]


def test_warnings_are_printed_without_failing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "warnings", lambda: ["x.py: 301 lines"])
    monkeypatch.setattr(checker, "problems", lambda: [])
    assert checker.main() == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("warn x.py: 301 lines\nok  ")
    assert captured.err == ""


def test_failures_are_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "problems", lambda: ["a.py:1: a comment"])
    assert checker.main() == 1
    assert "FAIL a.py:1: a comment" in capsys.readouterr().err


@pytest.mark.parametrize(
    "comment",
    [
        "# noqa",
        "# noqa: E501",
        "# noqa: BLE001, E501",
        "# type: ignore",
        "# type: ignore[attr-defined, misc]",
        "# pragma: no cover",
        "# pragma: no branch",
        "# fmt: off",
        "# fmt: skip",
        "# type: ignore[misc]  # noqa: E501",
    ],
)
def test_a_directive_alone_passes(rooted: Path, comment: str) -> None:
    path = write(rooted, "a.py", f"x = 1  {comment}\n")
    assert list(checker.comment_problems(path)) == []


@pytest.mark.parametrize(
    "comment",
    [
        "# noqa: E501 the URL is long",
        "# type: ignore[misc] because the stub is wrong",
        "# pragma: no cover - platform specific",
        "# fmt: off until the table ends",
        "# mypy: ignore-errors",
        "# noqa: why",
    ],
)
def test_a_directive_with_free_text_is_a_comment(rooted: Path, comment: str) -> None:
    path = write(rooted, "a.py", f"x = 1  {comment}\n")
    [reported] = checker.comment_problems(path)
    assert reported.startswith("a.py:1: a comment")


@pytest.mark.parametrize(
    "source",
    [
        "from datetime import datetime as dt\nmoment = dt.now()\n",
        "from datetime import date as day\nmoment = day.today()\n",
        "import datetime\nmoment = datetime.datetime.utcnow()\n",
        "import datetime as clock\nmoment = clock.date.today()\n",
        "import time\nmoment = time.time()\n",
        "import time as t\nmoment = t.time_ns()\n",
        "from time import time_ns as stamp\nmoment = stamp()\n",
        "moment = datetime.now(UTC)\n",
    ],
)
def test_clock_reads_are_found_through_aliases(rooted: Path, source: str) -> None:
    path = write(rooted, "src/motif/agent/blocks/x.py", source)
    [reported] = checker.clock_problems(path)
    assert reported == (
        "src/motif/agent/blocks/x.py:2: read the time from an injected clock or argument"
        if "\n" in source.rstrip()
        else "src/motif/agent/blocks/x.py:1: read the time from an injected clock or argument"
    )


@pytest.mark.parametrize(
    "source",
    [
        "import time\nstart = time.monotonic()\n",
        'TEXT = "call datetime.now() or time.time() to read the clock"\n',
        "moment = clock.now()\n",
        "from datetime import time\nnoon = time(12)\n",
        "import datetime\nnoon = datetime.time(12)\n",
    ],
)
def test_monotonic_timers_strings_and_injected_clocks_pass(rooted: Path, source: str) -> None:
    path = write(rooted, "src/motif/agent/blocks/x.py", source)
    assert list(checker.clock_problems(path)) == []


def test_computed_prefixes_are_known_module_names(rooted: Path) -> None:
    path = write(
        rooted,
        "packs/domain/demo/src/motif/packs/demo/rate.py",
        'SOURCE = "packs/demo/rate.py"\n'
        'LABEL = "rate"\n'
        "def a(x):\n"
        '    raise ValueError(f"{SOURCE}: x: bad")\n'
        "def b(x):\n"
        '    raise ValueError(f"{self.module}: x: bad")\n'
        "def c(x):\n"
        '    raise ValueError(f"{LABEL}: x: bad")\n'
        "def d(x):\n"
        '    raise ValueError(f"{x.name}: bad")\n'
        "def e(x):\n"
        '    raise ValueError(f"{source_file}: x: bad")\n',
    )
    known = frozenset({"packs/demo/rate.py"})
    found = list(checker.message_problems(path, known))
    assert [problem.split(": ")[0] for problem in found] == [
        "packs/domain/demo/src/motif/packs/demo/rate.py:8",
        "packs/domain/demo/src/motif/packs/demo/rate.py:10",
    ]


def test_pack_constants_are_read_only(rooted: Path) -> None:
    path = write(
        rooted,
        "packs/domain/demo/src/motif/packs/demo/words.py",
        'NAMES = {"a": 1}\n'
        "ITEMS = [1]\n"
        "SEEN = {1}\n"
        "SQUARES = {x: x * x for x in range(3)}\n"
        "KEYS: list[int] = []\n"
        "CACHE = dict()\n"
        "EVENS = [x for x in range(4) if x % 2 == 0]\n"
        'READ = MappingProxyType({"a": 1})\n'
        "ORDER = (1, 2)\n"
        "KINDS = frozenset({1})\n"
        "lower = []\n"
        "def f():\n"
        "    LOCAL = []\n"
        "    return LOCAL\n",
    )
    found = list(checker.mutable_problems(path))
    assert [problem.split(": ")[0] for problem in found] == [
        f"packs/domain/demo/src/motif/packs/demo/words.py:{line}" for line in range(1, 8)
    ]
    assert "NAMES is a mutable constant; use MappingProxyType, tuple or frozenset" in found[0]


def test_a_module_path_is_written_only_as_a_constant(rooted: Path) -> None:
    path = write(
        rooted,
        "src/motif/agent/ext/x.py",
        'MODULE = "ext/x.py"\n'
        'require_text("ext/x.py", "name", name)\n'
        'raise ValueError("core/y.py: value: wrong")\n'
        'note = "ext/x.py is fine as a word"\n',
    )
    known = frozenset({"ext/x.py", "core/y.py"})
    found = [problem.split(": ")[0] for problem in checker.path_literal_problems(path, known)]
    assert found == ["src/motif/agent/ext/x.py:2", "src/motif/agent/ext/x.py:3"]


def test_public_core_modules_list_their_exports(rooted: Path) -> None:
    listed = write(rooted, "src/motif/agent/ext/a.py", 'def f():\n    pass\n__all__ = ["f"]\n')
    unlisted = write(rooted, "src/motif/agent/sdk/b.py", "def f():\n    pass\n")
    private = write(rooted, "src/motif/agent/sdk/_c.py", "def f():\n    pass\n")
    block = write(rooted, "src/motif/agent/blocks/d/service.py", "def f():\n    pass\n")
    assert list(checker.exports_problems(listed)) == []
    assert "__all__" in next(iter(checker.exports_problems(unlisted)))
    assert list(checker.exports_problems(private)) == []
    assert list(checker.exports_problems(block)) == []


def test_secret_sizes_are_named_constants(rooted: Path) -> None:
    path = write(
        rooted,
        "src/motif/agent/ext/x.py",
        "TOKEN_BYTES = 16\n"
        "a = secrets.token_hex(TOKEN_BYTES)\n"
        "b = secrets.token_hex(16)\n"
        "c = secrets.token_urlsafe()\n"
        "d = token_bytes(nbytes=8)\n",
    )
    found = [problem.split(": ")[0] for problem in checker.token_problems(path)]
    assert found == [
        "src/motif/agent/ext/x.py:3",
        "src/motif/agent/ext/x.py:4",
        "src/motif/agent/ext/x.py:5",
    ]


def test_built_in_refusal_reasons_are_named_through_the_enum(rooted: Path) -> None:
    write(
        rooted,
        "src/motif/agent/core/mediation/reasons.py",
        'class RefusalReason(StrEnum):\n    POLICY_DENIED = "policy_denied"\n',
    )
    path = write(
        rooted,
        "src/motif/agent/core/mediation/kernel.py",
        'a = "policy_denied"\nb = RefusalReason.POLICY_DENIED\nc = "custom_reason"\n',
    )
    reasons = checker.refusal_reasons(rooted)
    assert reasons == frozenset({"policy_denied"})
    found = [problem.split(": ")[0] for problem in checker.reason_problems(path, reasons)]
    assert found == ["src/motif/agent/core/mediation/kernel.py:1"]


def test_locks_are_named_for_what_they_guard(rooted: Path) -> None:
    path = write(
        rooted,
        "a.py",
        "import threading\n"
        "_ATTACHING_LOCK = threading.Lock()\n"
        "_ATTACHING = threading.Lock()\n"
        "class A:\n"
        "    def __init__(self) -> None:\n"
        "        self._lock = threading.Lock()\n"
        "        self._state_lock = threading.RLock()\n"
        "        self._busy = threading.RLock()\n",
    )
    assert [problem.split(": ")[0] for problem in checker.lock_problems(path)] == [
        "a.py:3",
        "a.py:8",
    ]


def test_hypothesis_settings_must_repeat_the_same_examples(rooted: Path) -> None:
    path = write(
        rooted,
        "test_a.py",
        "from hypothesis import settings\n"
        "GOOD = settings(max_examples=5, derandomize=True, database=None, deadline=None)\n"
        "BAD = settings(max_examples=5, derandomize=True)\n"
        "WRONG = settings(derandomize=False, database=None, deadline=None)\n",
    )
    assert [problem.split(": ")[0] for problem in checker.hypothesis_problems(path)] == [
        "test_a.py:3",
        "test_a.py:4",
    ]


def test_hypothesis_settings_are_only_checked_where_hypothesis_is_imported(
    rooted: Path,
) -> None:
    path = write(rooted, "test_a.py", "settings = dict\nX = settings(a=1)\n")
    assert list(checker.hypothesis_problems(path)) == []


def test_pack_tools_are_async_verb_topic_functions(rooted: Path) -> None:
    path = write(
        rooted,
        "_tools.py",
        "async def parse_number(text: str) -> str:\n    return text\n"
        "def _decoded(data: str) -> bytes:\n    return data.encode()\n"
        "def parse_period(text: str) -> str:\n    return text\n"
        "async def number(text: str) -> str:\n    return text\n"
        "async def guess_number(text: str) -> str:\n    return text\n",
    )
    assert [problem.split(": ")[0] for problem in checker.tool_problems(path)] == [
        "_tools.py:5",
        "_tools.py:7",
        "_tools.py:9",
    ]
