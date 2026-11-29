"""Check facts the guide states against the motif-agent source.

Usage: python guide/generator/check_sources.py [path to the motif-agent checkout]

The path defaults to ../motif-agent next to this repository, or MOTIF_AGENT_DIR.
The check reads the generator sources as text, so it needs no dependencies.
Exit status is 1 when any statement no longer matches the code.
"""

import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("MOTIF_AGENT_DIR", HERE.parents[2] / "motif-agent"))
PKG = AGENT / "src" / "motif" / "agent"
failures = []


def source(relative):
    return (PKG / relative).read_text(encoding="utf-8")


def expect(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f" ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(label)


def tree_text():
    return "\n".join(p.read_text(encoding="utf-8") for p in PKG.rglob("*.py"))


everything = tree_text()

# 1. Audit event types: the table on the Audit page must list exactly the enum members.
enum_body = source("core/audit.py").split("class AuditEventType", 1)[1].split("class AuditUnavailable", 1)[0]
code_events = set(re.findall(r'= "([a-z]+\.[a-z]+)"', enum_body))
doc_events = set(re.findall(r'\("([a-z]+\.[a-z]+)", "', (HERE / "extra_pages.py").read_text(encoding="utf-8").split("AUDIT_EVENTS = [", 1)[1].split("]\n", 1)[0]))
expect("audit event types match AuditEventType", code_events == doc_events, f"only in code: {sorted(code_events - doc_events)}; only in docs: {sorted(doc_events - code_events)}")

# 2. Reason codes in the dictionary must exist in the source.
build = (HERE / "build.py").read_text(encoding="utf-8")
reasons = build.split("REASONS = [", 1)[1].split("def reason_table", 1)[0]
missing = []
for category, codes in re.findall(r'\("([^"]+)", "([^"]+)", ', reasons):
    for code in re.split(r",\s*", codes):
        base = re.sub(r"&lt;[^&]*&gt;|:\[[^\]]*\]", "", code).rstrip(":").strip()
        if base in ("cancelled", "예외 클래스 이름"):
            continue
        if base not in everything:
            missing.append(base)
expect("every reason code exists in the source", not missing, ", ".join(missing))

# 3. Numbers the guide states.
facts = [
    ("Permit TTL is 30 seconds", r"PERMIT_TTL = timedelta\(seconds=30\)", "sdk/runtime.py"),
    ("Receipt lifetime is 5 minutes", r"RECEIPT_TTL = timedelta\(minutes=5\)", "sdk/runtime.py"),
    ("outstanding Permit limit is 4096", r"DEFAULT_MAX_OUTSTANDING_PERMITS = 4096", "core/kernel.py"),
    ("evidence record limit is 65536", r"DEFAULT_MAX_EVIDENCE_RECORDS = 65536", "core/receipt.py"),
    ("open run limit is 1024", r"DEFAULT_MAX_OPEN_RUNS = 1024", "ext/otel.py"),
    ("suspended run limit is 1024", r"DEFAULT_MAX_SUSPENDED_RUNS = 1024", "sdk/runtime.py"),
    ("closing_seconds default is 30", r"DEFAULT_CLOSING_SECONDS = 30\.0", "sdk/runtime.py"),
    ("diagnostics are limited to 10 entries", r"MAX_DIAGNOSTICS = 10\b", "core/receipt.py"),
    ("diagnostic fields are limited to 200 characters", r"MAX_DIAGNOSTIC_FIELD_LENGTH = 200", "core/receipt.py"),
]
for label, pattern, where in facts:
    expect(label, re.search(pattern, source(where)) is not None, where)

# 4. The guide must not claim a rollback mechanism it does not have.
expect("no tool-effect rollback or compensation in the runtime", not re.search(r"compensat|undo_effect|rollback_effect", everything, re.I))

sys.exit(1 if failures else 0)
