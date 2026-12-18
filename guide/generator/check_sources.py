import argparse
import ast
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTENT = HERE.parent / "content"
DEFAULT_AGENT = HERE.parents[1]
LIMITS = {
    "max_open_runs": ("sdk/execution/limits.py", "DEFAULT_MAX_OPEN_RUNS"),
    "max_suspended_runs": ("sdk/execution/limits.py", "DEFAULT_MAX_SUSPENDED_RUNS"),
    "max_agent_depth": ("sdk/execution/limits.py", "DEFAULT_MAX_AGENT_DEPTH"),
    "max_parallel_verifications": ("sdk/execution/limits.py", "DEFAULT_MAX_PARALLEL_VERIFICATIONS"),
    "max_verifications_in_flight": ("sdk/execution/limits.py", "DEFAULT_MAX_VERIFICATIONS_IN_FLIGHT"),
    "max_release_records": ("sdk/execution/scopes.py", "DEFAULT_MAX_RELEASE_RECORDS"),
    "max_outstanding_permits": ("_internal/runtime/mediation.py", "DEFAULT_MAX_OUTSTANDING_PERMITS"),
    "max_evidence_records": ("_internal/runtime/receipts.py", "DEFAULT_MAX_EVIDENCE_RECORDS"),
}


def assignments(path, class_name=None):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    body = tree.body
    if class_name is not None:
        body = next(node.body for node in body if isinstance(node, ast.ClassDef) and node.name == class_name)
    return {
        target.id: node.value
        for node in body if isinstance(node, ast.Assign)
        for target in node.targets if isinstance(target, ast.Name)
    }


def check(agent):
    package = agent / "src/motif/agent"
    audit_events = {
        ast.literal_eval(value)
        for value in assignments(package / "kernel/audit.py", "AuditEventType").values()
    }
    limits = {
        option: ast.literal_eval(assignments(package / path)[name])
        for option, (path, name) in LIMITS.items()
    }
    errors = []
    for language in ("ko", "en"):
        audit = (CONTENT / language / "audit.html").read_text(encoding="utf-8")
        documented_events = set(re.findall(r"<code>([a-z]+\.[a-z]+)</code>", audit))
        if documented_events != audit_events:
            errors.append(f"{language}/audit.html: event names differ from AuditEventType")
        config = (CONTENT / language / "configuration.html").read_text(encoding="utf-8")
        for option, default in limits.items():
            rows = [row for row in re.findall(r"<tr>.*?</tr>", config) if f"<code>{option}</code>" in row]
            if len(rows) != 1 or not re.search(rf"(?<![0-9,]){default:,}(?![0-9,])", rows[0]):
                errors.append(f"{language}/configuration.html: {option} default differs from the runtime")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", type=Path, default=DEFAULT_AGENT, nargs="?")
    args = parser.parse_args()
    errors = check(args.agent)
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print("Audit events and runtime limits match in both languages.")


if __name__ == "__main__":
    main()
