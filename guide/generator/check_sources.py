import argparse
import ast
import html
import importlib
import importlib.util
import re
from pathlib import Path

from tystio.agent._surface import tier_of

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


EXAMPLE_DIRECTORIES = ("snippets", "start", "testing", "models")
IMPORT_STATEMENT = re.compile(
    r"^[ \t]*from (tystio\.agent[\w.]*) import (?:\(([^)]*)\)|([^\n]*))", re.MULTILINE
)
RETIRED_NAMES = {"DEFAULT_PROMPT", "ruleset_inspector"}
INTERNAL_MARK = "Internal"


def resolve_module(token):
    for candidate in (token, f"tystio.agent.{token}"):
        if not candidate.startswith("tystio.agent"):
            continue
        try:
            return importlib.import_module(candidate)
        except ImportError:
            continue
    return None


def public_names(module):
    return set(getattr(module, "__all__", ()))


def documented(name, modules):
    if name.endswith("*"):
        return any(item.startswith(name[:-1]) for module in modules for item in public_names(module))
    owner, _, member = name.partition(".")
    return any(owner in public_names(module) and (not member or hasattr(getattr(module, owner), member)) for module in modules)


def check_migration_row(language, row):
    head, cell = re.match(r"<tr><th[^>]*>(.*?)</th><td>(.*?)</td></tr>", row).groups()
    old_tokens = re.findall(r"<code>([^<]+)</code>", head)
    new_modules = [module for token in re.findall(r"<code>([^<]+)</code>", cell) if (module := resolve_module(token))]
    sentences = [sentence for sentence in re.split(r"(?<=[.다])\s", cell) if INTERNAL_MARK not in sentence]
    new_names = [
        token for sentence in sentences for token in re.findall(r"<code>([^<]+)</code>", sentence)
        if resolve_module(token) is None and token != "core" and not token.startswith(("core.", "kernel"))
    ]
    errors = []
    if new_modules:
        old_names = [token for token in old_tokens if resolve_module(token) is None and "." not in token and token != "core"]
        names, owners = old_names + new_names, new_modules
    else:
        names = new_names
        owners = [module for token in old_tokens if (module := resolve_module(token))]
    for name in names:
        if name not in RETIRED_NAMES and not documented(name, owners):
            errors.append(f"{language}/migration.html: {name} is not public in the documented module")
    return errors


def check_migration(language):
    page = (CONTENT / language / "migration.html").read_text(encoding="utf-8")
    table = page.split('<h2 id="imports">', 1)[1].split("</tbody>", 1)[0]
    return [error for row in re.findall(r"<tr><th scope=\"row\">.*?</tr>", table) for error in check_migration_row(language, row)]


def check_import_tiers():
    pages = CONTENT.glob("*/*.html")
    examples = (path for directory in EXAMPLE_DIRECTORIES for path in (HERE / directory).glob("*.py"))
    errors = []
    for path in sorted([*pages, *examples]):
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".html":
            text = html.unescape(re.sub(r"<[^>]+>", "", text))
        for module in sorted(set(imported_modules(text))):
            if tier_of(module) == "internal":
                errors.append(f"{path.relative_to(HERE.parent)}: imports {module}, which is Internal")
    return errors


def imported_modules(text):
    for module, grouped, inline in IMPORT_STATEMENT.findall(text):
        is_package = hasattr(importlib.import_module(module), "__path__")
        for name in re.findall(r"\w+", grouped or inline):
            submodule = f"{module}.{name}"
            yield submodule if is_package and importlib.util.find_spec(submodule) else module


def check(agent):
    package = agent / "src/tystio/agent"
    audit_events = {
        ast.literal_eval(value)
        for value in assignments(package / "kernel/audit.py", "AuditEventType").values()
    }
    limits = {
        option: ast.literal_eval(assignments(package / path)[name])
        for option, (path, name) in LIMITS.items()
    }
    errors = check_import_tiers()
    for language in ("ko", "en"):
        errors.extend(check_migration(language))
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
    print(
        "Audit events, runtime limits and moved import paths match in both languages, "
        "and every documented import is Public or Extension."
    )


if __name__ == "__main__":
    main()
