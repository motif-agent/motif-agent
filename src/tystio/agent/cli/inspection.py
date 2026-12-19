import argparse
import asyncio
import contextlib
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tystio.agent.app.pack import find_packs, load_pack
from tystio.agent.cli.common import FAILURE, json_text, load_viewer, loaded_app
from tystio.agent.devtools.app import AgentApp
from tystio.agent.devtools.checks import (
    evaluate_posture,
    render_record,
    render_text,
    runtime_warnings,
)
from tystio.agent.sdk.security.config import SecurityPosture

MODULE = "cli/inspection.py"

CHECK_FAILED = 4

LIVE_NOT_READY = 5

PACKS_HINT = (
    "install the packs you use as extras of the core, "
    "such as pip install 'tystio-agent[ko,pdf]' or 'tystio-agent[all]'"
)


def manifest_command(arguments: argparse.Namespace) -> int:
    with contextlib.redirect_stdout(sys.stderr):
        text = json_text(load_viewer("manifest").build_manifest(loaded_app(arguments.app)))
    if arguments.output is None:
        sys.stdout.write(text)
        return 0
    output = Path(arguments.output)
    output.write_text(text, encoding="utf-8")
    print(f"wrote the manifest to {output}")
    return 0


def _belongs_to_tystio(module: str | None) -> bool:
    """A missing ``tystio`` module is a broken install; any other is an extra not installed."""
    return module is None or module == "tystio" or module.startswith("tystio.")


def _pack_record(found: Any, *, load: bool) -> dict[str, Any]:
    record: dict[str, Any] = {
        "name": found.name,
        "target": found.target,
        "distribution": found.distribution,
    }
    if not load:
        return record
    try:
        pack = load_pack(found)
    except ModuleNotFoundError as error:
        record["error" if _belongs_to_tystio(error.name) else "missing"] = str(error)
    except Exception as error:  # noqa: BLE001 -- a pack that fails to load is listed with its error
        record["error"] = str(error)
    else:
        record.update(
            group=pack.group,
            license=pack.license,
            languages=list(pack.languages),
            locales=list(pack.locales),
        )
    return record


def _mark_shared_names(records: list[dict[str, Any]]) -> None:
    counts = Counter(record["name"] for record in records)
    for record in records:
        if counts[record["name"]] > 1:
            record["error"] = (
                f"{counts[record['name']]} installed distributions declare the pack "
                f"'{record['name']}'; uninstall all but one, because tool ids, policies and "
                "audit records name a pack only by its name"
            )


def pack_list_command(arguments: argparse.Namespace) -> int:
    records = [_pack_record(found, load=arguments.load) for found in find_packs()]
    _mark_shared_names(records)
    failed = any("error" in record for record in records)
    if arguments.format == "json":
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return FAILURE if failed else 0
    if not records:
        print(f"no packs installed; {PACKS_HINT}")
    for record in records:
        line = f"{record['name']}  {record['target']}  ({record['distribution'] or 'unknown'})"
        if "group" in record:
            line += f"  group={record['group']}"
        if "missing" in record:
            line += f"  NEEDS EXTRA {record['missing']}"
        if "error" in record:
            line += f"  FAIL {record['error']}"
        print(line)
    return FAILURE if failed else 0


def check_command(arguments: argparse.Namespace) -> int:
    app = loaded_app(arguments.app)
    required = None if arguments.posture is None else SecurityPosture(arguments.posture)
    outcome = evaluate_posture(
        app.runtime.security_report(),
        required,
        forbid_development=arguments.forbid_development,
        location=f"{MODULE}: check",
        warnings=runtime_warnings(app.runtime),
    )
    static = _static_reports(app) if arguments.static else None
    failed = bool(outcome.problems) or (static is not None and static[1])
    status = CHECK_FAILED if failed else 0
    if arguments.format == "json":
        record = render_record(outcome)
        if static is not None:
            record["static"] = static[0]
        sys.stdout.write(json_text(record))
    else:
        sys.stdout.write(render_text(outcome))
        if static is not None:
            sys.stdout.write(_static_text(static[0]))
    for warning in outcome.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for problem in outcome.problems:
        print(problem, file=sys.stderr)
    if not arguments.live:
        if required is SecurityPosture.SECURE and status == 0:
            print(
                "note: checked the declared configuration only; the journal and audit store "
                "were not contacted (add --live to check them)",
                file=sys.stderr,
            )
        return status
    health = asyncio.run(app.runtime.health())
    for code in health.detail:
        print(f"live: {code}", file=sys.stderr)
    if not health.ready:
        print("live: not ready", file=sys.stderr)
        return status or LIVE_NOT_READY
    print("live: ready", file=sys.stderr)
    return status


def _static_reports(app: AgentApp) -> tuple[list[dict[str, Any]], bool]:
    """Each agent's static findings, and whether any is an error (a definite violation)."""
    viewer = load_viewer("check --static")
    configuration = app.runtime.inventory().analysis
    secure = app.runtime.posture is SecurityPosture.SECURE
    reports = [
        viewer.analyze(agent, configuration, requires_release=secure) for agent in app.agents
    ]
    records = [viewer.static_record(report) for report in reports]
    return records, any(viewer.has_violation(report) for report in reports)


def _static_text(records: Sequence[dict[str, Any]]) -> str:
    lines = ["static analysis (advice for development; it does not replace runtime checks):"]
    for record in records:
        lines.append(f"  {record['agent']}: {record['overall']}")
        lines.extend(
            f"    {finding['outcome']}: {finding['location']}: {finding['code']}: "
            f"{finding['message']}"
            for finding in record["findings"]
            if finding["outcome"] != "ok"
        )
    return "\n".join(lines) + "\n"
