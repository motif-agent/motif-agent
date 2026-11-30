<p align="right"><b>English</b> · <a href="https://github.com/motif-agent/motif-agent/blob/main/README.ko.md">한국어</a></p>

<div align="center">

<img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/banner.svg" alt="motif-agent: Mediate every call. Release what passes. A contract-based runtime for plain Python agents." width="100%">

<br>
<br>

<p>
A contract-based runtime that mediates the model and tool calls of agents written in plain Python,<br>
and releases only results that pass the checks their policy requires.
</p>

<p>
<a href="https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml"><img src="https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="https://pypi.org/project/motif-agent/"><img src="https://img.shields.io/pypi/v/motif-agent?style=flat-square&label=pypi&labelColor=0B0B0B&color=292929" alt="PyPI version"></a>
<a href="https://pypi.org/project/motif-agent/"><img src="https://img.shields.io/pypi/pyversions/motif-agent?style=flat-square&label=python&labelColor=0B0B0B&color=292929" alt="Python versions"></a>
<a href="#requirements"><img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS-292929?style=flat-square&labelColor=0B0B0B" alt="Platform: Linux | macOS"></a>
<a href="#requirements"><img src="https://img.shields.io/badge/dependencies-motif--viewer-292929?style=flat-square&labelColor=0B0B0B" alt="One required dependency: motif-viewer"></a>
<a href="https://github.com/motif-agent/motif-agent/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/typing-mypy%20strict-292929?style=flat-square&labelColor=0B0B0B" alt="Typed, checked with mypy strict"></a>
<a href="https://github.com/motif-agent/motif-agent/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-292929?style=flat-square&labelColor=0B0B0B" alt="License: Apache-2.0"></a>
</p>

<p>
<a href="#quick-start"><b>Quick Start</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#preview"><b>Demo</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#usage"><b>Usage</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://motif-agent.github.io/motif-doc"><b>Documentation</b></a>
</p>

</div>

<br>

## Preview

<div align="center">
<img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/demo.gif" alt="A terminal runs a small support agent twice with motif-agent run: the first answer cites a source and is released, the second has no source and is blocked with the diagnostic sources_missing. motif-agent trace then rebuilds the blocked run from the audit log, and motif-agent dev opens the viewer, where the same two questions are run from the agent's run panel." width="100%">
<br>
<sub>Real output from the <a href="#try-an-agent-from-the-command-line">support agent below</a>. The terminal frames are rendered from captured stdout, the viewer frames are screenshots of the page <code>motif-agent dev</code> serves. CLI messages are in English; motif-viewer messages are in Korean.</sub>
</div>

<br>

## Why motif agent

An agent is a loop that calls models and tools and then hands something back. The model decides what to call. Whatever it returns goes straight to the user, the database or the next system. Instructions in a prompt can be ignored, and a log tells you what went wrong only after it went out.

motif agent puts a contract between the agent and the outside world:

- **Every managed call passes a kernel.** `ctx.invoke` and `ctx.call` go through a mediation kernel that checks the route, the policy and the permit before the adapter runs. A route nobody registered is denied, not attempted. Calls made straight to an SDK or HTTP client, outside `ctx` and `motif.agent.bridge`, are not seen.
- **Nothing leaves without the checks its policy requires.** `ctx.release` looks at the value actually being released. If a required verification is missing, it is run then, and if the value changed after it was verified, it is verified again. Verifications run there get no evidence, so a verifier that checks against sources needs `ctx.verify(dimension, value, evidence=...)` before the release. A failed or unknown verdict blocks the value.
- **Tool side effects are journaled.** `ctx.call` records each effect before it is dispatched, so an outcome that was never confirmed is reported as unknown instead of silently retried.
- **Every decision leaves an audit event.** Runs, operations, verifications and release decisions are written as events with reason codes, without prompts, payloads or model output. The OpenTelemetry bridge is separate: functions wrapped in `observe` record their arguments and return values by default, and mediated call bodies are recorded with `record_calls=True`.
- **Your agent stays a plain `async` function.** There is no agent class to inherit. Decorators are optional, and the same controls apply to code that uses `Context` directly. Agents, blocks, tools and adapters must be `async`. A verifier may be a plain function, and it then runs on the event loop. A synchronous client can sit behind an adapter through `asyncio.to_thread`.
- **Existing code can start with its outputs.** `OutputGate` checks a value your code already produced, from synchronous code, and `GateMode.REPORT` records what it would have blocked without blocking it.

<br>

## Features

<table>
<tr>
<td width="50%" valign="top">

**Default-deny mediation kernel**<br>
<sub>Model, lookup and tool calls are routed by `(kind, resource, action)`. Each call gets a single-use permit bound to that operation. Unregistered routes fail with `unregistered_operation`.</sub>

</td>
<td width="50%" valign="top">

**Release gate with receipts**<br>
<sub>Verifiers issue a receipt per dimension: `pass`, `fail`, `unknown` or `not_applicable`. `ctx.release` decides `release`, `block`, `revise`, `abstain` or `human_review` from those receipts and the current policy. A `fail` on a dimension in `revisable_dimensions` gives `revise` with its diagnostics instead of `block`.</sub>

</td>
</tr>
<tr>
<td valign="top">

**Plain Python, optional decorators**<br>
<sub>`@agent(requires=[...])`, `@block`, `@register` and `@verifier` are thin wrappers. `@agent` and `@block` can also declare `calls=[...]`, the routes a node may use.</sub>

</td>
<td valign="top">

**Effect journal for tools**<br>
<sub>`ctx.call` journals intent, authorization, dispatch and outcome. Unconfirmed results raise `ToolOutcomeUnconfirmed`. File and Postgres journals keep state across restarts.</sub>

</td>
</tr>
<tr>
<td valign="top">

**Audit trail with data minimisation**<br>
<sub>JSON Lines and SQLite audit sinks, a local-first outbox, and an OpenTelemetry bridge. Audit events carry reason codes and IDs, not prompts or payloads. Spans can carry bodies: `observe` records arguments and return values unless the bridge has `capture_bodies=False`, and `record_calls=True` adds mediated call bodies.</sub>

</td>
<td valign="top">

**Secure by default, development on request**<br>
<sub>`SecurityConfig()` is SECURE and refuses to start without what it needs. `Runtime.development(...)` relaxes that for local work, and `security_report()` says exactly what is active, not declared or disabled.</sub>

</td>
</tr>
<tr>
<td valign="top">

**22 standard blocks**<br>
<sub>`classify`, `extract`, `retrieve`, `rerank`, `text_to_sql`, `query_sql`, `guardrail`, `mask_pii`, `structured_output` and more, with paired verifiers and provider contracts for models, search, master data and SQL.</sub>

</td>
<td valign="top">

**Bring the stack you already use**<br>
<sub>`motif.agent.bridge` mediates provider SDKs at the HTTP, function and process boundary, including Claude Agent SDK tools. Extensions cover LangChain models and tools (also inside LangGraph graphs), MCP servers and an OpenAI-compatible provider.</sub>

</td>
</tr>
<tr>
<td valign="top">

**Developer tools**<br>
<sub>`motif-agent run` tries an agent once in the development posture, `trace` rebuilds a run from the audit log, `manifest` writes the structure for the motif viewer, and `dev` serves that viewer with a run button. `--replay` reruns from recordings.</sub>

</td>
<td valign="top">

**Static check before running**<br>
<sub>`motif.agent.ext.analyzer` reads an agent's calls and reports unregistered routes, missing releases and unawaited calls, and states the assumptions it made.</sub>

</td>
</tr>
</table>

<br>

## Quick start

### Requirements

Python 3.12 or later on Linux or macOS. The only required dependency is [motif-viewer](https://pypi.org/project/motif-viewer/).

### Install

```bash
pip install motif-agent
```

Optional features are installed as extras, for example:

```bash
pip install 'motif-agent[sql,otel]'
```

The [extras table](#extras) lists what each one installs. To work on motif-agent itself, install from source instead; see [Contributing](#contributing).

Check the install:

```bash
python -c "import motif.agent.sdk, motif.viewer; print('ok')"
```

### First run

The code below runs as-is in an environment with only this package installed, and prints `release`.

```python
import asyncio

from motif.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult, Runtime


async def echo_model(request: dict) -> dict:
    return {"text": f"hello, {request['message']}"}


async def chat_agent(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {"message": message}
    )
    return await ctx.release({"answer": reply["text"]})


runtime = Runtime.development(models={"chat-model": echo_model})


async def main() -> None:
    async with runtime.run("run-1") as ctx:
        print((await chat_agent(ctx, "hi")).decision)


asyncio.run(main())
```

```text
release
```

The model call went through the kernel on the route `(model_call, chat-model, MODEL_ACTION)`, and the answer went through the release gate. This policy requires no verification, so the gate releases it.

> [!IMPORTANT]
> `Runtime.development(...)` is a development configuration and does not provide production-grade protection. See the [developer docs](https://motif-agent.github.io/motif-doc) for the production configuration (SECURE).

<br>

## Usage

### Try an agent from the command line

A small support agent: it searches two policy snippets with a registered tool, drafts an answer with a model, and its policy requires the dimension `answer.sources_cited` before anything is released. The model here is a local function so the example runs offline.

```python
@verifier(CITED, verifier_id="sources-cited")
def sources_cited(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if json.loads(subject.content).get("sources"):
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("sources_missing"),))


@agent(requires=[CITED])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    passages = await retrieve(ctx, question)
    return await ctx.release(await draft(ctx, question, passages))
```

<details>
<summary>Full <code>support_app.py</code></summary>

<br>

```python
import json
from collections.abc import Sequence

from motif.agent.devtools import AgentApp
from motif.agent.ext.audit_jsonl import JsonlAuditSink
from motif.agent.sdk import (
    Context,
    Diagnostic,
    Operation,
    OperationKind,
    ReleaseResult,
    Runtime,
    Snapshot,
    Verdict,
    VerificationResult,
    agent,
    block,
    register,
    verifier,
)

CITED = "answer.sources_cited"
ANSWER_ROUTE = (OperationKind.MODEL_CALL, "answer-model", "complete")
POLICIES = {
    "refund.md#2": "Unused items can be refunded within 14 days.",
    "shipping.md#1": "Shipping starts within 2 business days.",
}


@register("documents", "search")
async def search_documents(query: str) -> list[dict[str, str]]:
    words = [word.strip("?.,!") for word in query.lower().split() if len(word) > 3]
    return [
        {"doc": doc, "text": text}
        for doc, text in POLICIES.items()
        if any(word in text.lower() for word in words)
    ]


@block(role="retrieve")
async def retrieve(ctx: Context, question: str) -> list[dict[str, str]]:
    return await search_documents(ctx, f"{ctx.run_id}:search", question)


@block(role="generate")
async def draft(ctx: Context, question: str, passages: list[dict[str, str]]) -> dict[str, object]:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL,
        "answer-model",
        "complete",
        {"question": question, "passages": passages},
    )
    return {"answer": reply["text"], "sources": [p["doc"] for p in passages]}


@verifier(CITED, verifier_id="sources-cited")
def sources_cited(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if json.loads(subject.content).get("sources"):
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("sources_missing"),))


@agent(requires=[CITED])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    passages = await retrieve(ctx, question)
    return await ctx.release(await draft(ctx, question, passages))


async def answer_model(content: bytes, operation: Operation) -> bytes:
    request = json.loads(content)
    passages = request["passages"]
    text = passages[0]["text"] if passages else "I think so."
    return json.dumps({"text": text}).encode()


def app() -> AgentApp:
    runtime = Runtime.development(
        adapters={ANSWER_ROUTE: answer_model},
        registered=[search_documents],
        agents=[support_agent],
        verifiers=[sources_cited],
        audit=JsonlAuditSink("audit.jsonl"),
    )
    return AgentApp(runtime=runtime, agents=[support_agent], audit_path="audit.jsonl")
```

</details>

Run it twice from the directory that holds `support_app.py`:

```bash
motif-agent run --app support_app:app --agent support_agent --input '{"question": "Can I get a refund?"}' --run-id run-1
```

```text
decision: release
reason: ok
content: {"answer":"Unused items can be refunded within 14 days.","sources":["refund.md#2"]}
run_id: run-1
view the run: motif-agent trace --audit audit.jsonl --run run-1
```

```bash
motif-agent run --app support_app:app --agent support_agent --input '{"question": "Do you sell gift cards?"}' --run-id run-2
```

```text
decision: block
reason: failed:answer.sources_cited
diagnostic: sources_missing
run_id: run-2
view the run: motif-agent trace --audit audit.jsonl --run run-2
```

The second question finds no source, the verifier fails, and the gate blocks the answer. The last line suggests the `trace` command for the run. `run` works only when the runtime posture is development.

### Rebuild a run from the audit log

```bash
motif-agent trace --audit audit.jsonl --run run-2 --format mermaid
```

```text
flowchart TD
  run_root["run: run-2<br/>run.started, release.decided:block, run.completed:block"]
  op0["c46a069d334f4f7aa8ead442c4d03185<br/>support_app.retrieve<br/>block.started, block.completed"]
  op1["588373dc9c084afcbf8a1661eac421bd<br/>support_app.search_documents<br/>effect.transitioned:intent_recorded, effect.transitioned:authorized, effect.transitioned:dispatched, operation.authorized, effect.transitioned:confirmed, operation.completed"]
  op2["53280b5798e04171a511ff0efac7cb2c<br/>support_app.draft<br/>block.started, block.completed"]
  op3["50ebd67f39bc4009a929f98f26b9e41d<br/>support_app.draft<br/>operation.authorized, operation.completed"]
  op4["f54ae9df4af14c72952bf9c3054fe56d<br/>support_app.support_agent<br/>verification.completed:fail"]
  run_root --> op0
  run_root --> op2
  run_root --> op4
  op0 --> op1
  op2 --> op3
  classDef unknown stroke-dasharray: 4 4
```

Operations are grouped by `operation_id` and `parent_operation_id`. Without `--format mermaid` the same tree is printed as JSON.

### Try agents from the viewer

```bash
motif-agent dev --app support_app:app
```

```text
agent viewer: http://127.0.0.1:8000/index.html?manifest=manifest.json&watch=1&run=run&token=<token>
runs use the development runtime; press Ctrl+C to stop
```

Open the printed address. The page draws agents, blocks, tools, verifier slots and the release gate, and redraws when a `.py` file changes. Selecting an agent shows its inputs and a JSON box: each run goes through `motif-agent run --json` in a new process, so policy, verifiers and the release gate apply as on the command line, and the page shows the decision, reason, output, diagnostic codes, `run_id` and, when the audit log carries one, `trace_id`. What happened inside a run is in `motif-agent trace` or, with the OpenTelemetry bridge, in your tracing backend.

To share the structure without running anything, write a static page instead:

```bash
motif-agent manifest --app support_app:app -o manifest.json
motif-viewer page -o viewer --manifest manifest.json
```

### Unregistered calls are denied

```python
import asyncio

from motif.agent.core.kernel import MediationDenied
from motif.agent.sdk import MODEL_ACTION, OperationKind, Runtime


async def echo_model(request: dict) -> dict:
    return {"text": request["message"]}


runtime = Runtime.development(models={"chat-model": echo_model})


async def main() -> None:
    async with runtime.run("run-1") as ctx:
        try:
            await ctx.invoke(OperationKind.MODEL_CALL, "other-model", MODEL_ACTION, {"text": "hi"})
        except MediationDenied as denied:
            print("denied:", denied.reason)


asyncio.run(main())
```

```text
denied: unregistered_operation
```

### Check an output from existing code

`OutputGate` checks a value that your code already produced. Nothing else has to change: the code may be synchronous, and the calls that produced the value are not mediated. Each `check` opens one run, passes the evidence to every verifier, and then asks the release gate.

```python
import json
from collections.abc import Sequence

from motif.agent.sdk import (
    Diagnostic,
    GateMode,
    OutputGate,
    Snapshot,
    Verdict,
    VerificationResult,
    verifier,
)


@verifier("answer.grounded", verifier_id="grounded")
def grounded(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if not evidence:
        return VerificationResult(Verdict.UNKNOWN, (Diagnostic("no_evidence"),))
    answer = json.loads(subject.content)["answer"]
    texts = [json.loads(item.content)["text"] for item in evidence]
    if any(answer in text for text in texts):
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("unsupported", "answer"),))


gate = OutputGate(verifiers=[grounded], revisable=["answer.grounded"])
documents = [{"text": "Unused items can be refunded within 14 days."}]

for answer in ["within 14 days", "within 30 days"]:
    result = gate.check({"answer": answer}, evidence=documents)
    print(result.decision, result.reason, [d.code for d in result.diagnostics])

shadow = OutputGate(verifiers=[grounded], mode=GateMode.REPORT)
result = shadow.check({"answer": "within 30 days"}, evidence=documents)
print(result.decision, "judged:", result.judged, "enforced:", result.enforced)
```

```text
release ok []
revise failed:answer.grounded ['unsupported']
release judged: block enforced: False
```

- Every verifier's dimension is required unless `require=[...]` names a subset, so a verifier cannot be registered and then silently skipped.
- `GateMode.REPORT` releases the value and keeps the judgement: `judged` says what enforcement would have done, the audit event keeps the real decision with `enforced=false`, and `security_report()` reports `release_enforcement` as disabled. Only verification shortfalls go unenforced; a forged or mismatched receipt, a missing policy or a failed audit write is still enforced. The SECURE posture refuses this mode.
- `check` is for code without a running event loop. Inside one, use `await gate.acheck(...)`. `normalize=` converts values such as dates before they are checked; values must otherwise be JSON.
- `OutputGate(runtime=...)` uses a runtime you configured, for example a SECURE one, and takes its policy from it.

`Runtime.development(...)` takes the same release options for agents that run through `ctx`: `require=[...]`, `revisable=[...]`, `enforce=False` for report-only releases, `audit=` for a sink, and `adapters=` for routes beyond `MODEL_ACTION`. It warns with `SdkWarning` when a verifier's dimension is never required, because release would not run that verifier.

### Ask the runtime what it actually protects

```python
from motif.agent.sdk import Runtime

report = Runtime.development(models={}).security_report()
print(report.posture, "weakened:", report.weakened)
for state in report.protections:
    if state.status == "disabled":
        print(f"  {state.protection}: {state.detail}")
```

```text
development weakened: True
  policy_bundle: static policy layers are used without a policy bundle
  risk_tiering: static policy layers are used without a policy bundle
  execution_guard: static policy layers are used without a policy bundle
  permission_policy: static policy layers are used without a policy bundle
  delegation_control: static policy layers are used without a policy bundle
```

A SECURE runtime refuses to start without what it needs:

- a `policy_holder` with a signed policy bundle, and a `principal_directory` for that bundle
- an audit sink that records, passed as `Runtime.local(audit=...)`
- an asymmetric `receipt_signer` and `receipt_verifier` once receipts are in use (install `motif-agent[asymmetric]` for Ed25519); a symmetric key needs `allow_symmetric_receipts=True`
- a durable effect journal when tool routes are registered
- `state_mode` bootstrap or restore when durable state is used

The [developer docs](https://motif-agent.github.io/motif-doc) describe what each feature requires.

### Check an agent before it runs

```python
from motif.agent.ext.analyzer import check
from motif.agent.ext.analyzer_facts import facts_of

from support_app import app, support_agent

report = check(facts_of(support_agent), app().runtime.analysis_configuration())
for finding in report.findings:
    print(finding.status, finding.code)
```

```text
proven route_registered
proven route_registered
proven release_present
deferred required_dimension_deferred
```

`proven` means the call is present in the code. `deferred` means the release gate will enforce it at runtime. The static result never replaces runtime enforcement.

<br>

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture-dark.svg">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture.svg" alt="Architecture: a plain async agent calls ctx.invoke, ctx.call, ctx.verify and ctx.release. Calls pass the mediation kernel (route registry, policy layers or a signed bundle, permits and approvals, effect journal). Verifiers issue receipts with pass, fail, unknown or not_applicable. The release gate returns release, block, revise, abstain or human_review. Every step is written to the audit log. Below are the packages core, sdk, blocks, bridge, ext and devtools, and the one required dependency motif.viewer." width="100%">
</picture>

| Package | Responsibility |
|---|---|
| `motif.agent.core` | Mediation kernel and permits, policy layers and bundles, permissions and delegation, approval ledger, receipt verification and the release gate, effect journal contract, information labels. |
| `motif.agent.sdk` | Public API: `Runtime`, `Context`, `OutputGate`, `SecurityConfig` and `SecurityReport`, the `agent` / `block` / `register` / `verifier` decorators, audit contracts, backends and `VerifiedStream`. |
| `motif.agent.blocks` | 22 standard blocks, one folder each, with paired verifiers and provider contracts in `repository`. |
| `motif.agent.bridge` | Seams that put provider SDKs and external processes behind the kernel: HTTP transport, model proxy, Claude Agent SDK tools, request rule sets. |
| `motif.agent.ext` | Extensions: Ed25519 signing, durable logs and journals, JSONL / SQLite / outbox audit sinks, Postgres effect journal, MCP, LangChain, OpenTelemetry, human review, record and replay, the static analyzer, the OpenAI-compatible provider. |
| `motif.agent.devtools` | `AgentApp`, the manifest builder, slot compatibility checks, the `trace` reader and the `motif-agent` CLI. It takes no part in enforcement. |
| `motif.viewer` | Separate package ([motif-viewer](https://github.com/motif-agent/motif-viewer)) that motif-agent depends on: manifest schema, call analysis and the viewer page. Dependencies point one way, `motif.agent` to `motif.viewer`. |

<br>

## Comparison

How motif agent relates to other ways of keeping an agent in bounds. These are approaches, not specific products, and they can be combined.

| | Rules in the prompt | Filter on the final output | Tracing and observability | **motif agent** |
|---|:---:|:---:|:---:|:---:|
| Calls are checked before they run | No, the model decides | No | No, they are recorded | **Yes, in the kernel** |
| A call nobody registered | Up to the model | Not seen | Recorded | **Denied** |
| Output held until required checks pass | No | For what the filter checks | No | **Yes, per policy dimension** |
| Tool side effects tracked | No | No | As spans | **In an effect journal** |
| Record of why something was blocked | No | Depends on the filter | Usually not the decision | **Audit events with reason codes** |
| What changes in agent code | The prompt | A wrapper around the output | Instrumentation | **Calls go through `ctx`** |

The motif agent column holds for calls made through `ctx` or `motif.agent.bridge`; calls made straight to an SDK or HTTP client are not seen. motif agent enforces at runtime. It does not judge answer quality on its own: what a verifier checks is up to you, and the bundled standard blocks bring verifiers for their own outputs.

<br>

## Scope and limits

**Included**

- [x] Mediation kernel with route registry, policy layers, signed policy bundles, permits and approvals
- [x] Verifiers, receipts and the release gate with `release`, `block`, `revise`, `abstain` and `human_review`
- [x] `OutputGate` for outputs of existing code, and report-only releases in the development posture
- [x] Effect journal for tool calls (memory, file, Postgres)
- [x] Audit events with JSONL, SQLite and outbox sinks, and an OpenTelemetry bridge
- [x] 22 standard blocks with paired verifiers
- [x] Bridges for provider SDKs, LangChain (also inside LangGraph graphs), MCP
- [x] `motif-agent manifest`, `trace`, `run` and `dev`, and the static analyzer
- [x] CI on Python 3.12, 3.13 and 3.14, and a tag-triggered publish workflow

**Limits**

- Values that are verified or released, evidence, and model requests and responses must be JSON: keys are strings, and `NaN` or objects such as dates are refused (`OutputGate` takes `normalize=`).
- A receipt keeps at most 10 diagnostics of up to 200 characters per field, and audit events keep only the diagnostic codes.
- In the SECURE posture a failed audit write blocks the release with `audit_unavailable` and suspends the run (at most 1024 suspended runs, cleared with `abandon_suspended`). An outbox sink refuses new events once `max_pending_bytes` is reached, with the same result. The audit store is on the availability path.
- Audit sinks are synchronous. The bundled sinks make each event durable on the calling thread: the JSONL and outbox sinks call `fsync`, and the SQLite sink writes with `synchronous=FULL`.
- `VerifiedStream` buffers the whole output (1 MiB by default) and sends it only after the release; there is no token-by-token verified streaming.
- The kernel, open runs and permits are local to one process, so runs and receipts are not shared between processes or hosts.
- Audit storage is not tamper-proof.

The [developer docs](https://motif-agent.github.io/motif-doc) describe these limits and the reasons behind them.

<br>

## Contributing

Contributions are welcome. The project uses [uv](https://docs.astral.sh/uv/) and runs on Linux or macOS.

```bash
git clone https://github.com/motif-agent/motif-agent.git
cd motif-agent
uv sync --frozen
make quality
```

To use a checkout from another environment, install it by path, for example `pip install ./motif-agent` or `pip install './motif-agent[sql,otel]'`.

`make quality` runs ruff (lint and format check), mypy in strict mode, and pytest with branch coverage, which fails below 85%. `make dist-check` builds the package and checks the distributions with `twine check --strict` and `scripts/check_dist.py`. CI runs both on Python 3.12, 3.13 and 3.14 for every pull request and every push to `main`.

Please keep these project rules in mind:

- **One required dependency.** `[project] dependencies` is `motif-viewer` only, pinned by `tests/test_packaging.py`. Everything else is an extra.
- **One-way dependency.** `motif.agent` may import `motif.viewer`, never the reverse.
- **Shared namespace.** `motif` is a PEP 420 namespace package, so there is no `src/motif/__init__.py`.
- **One quick start.** `tests/test_quick_start.py` runs the quick start in `README.md` and `README.ko.md`, expects `release`, and checks that both are identical.
- **Error messages** use the form `<module path>: <subject>: <reason>`, with the path relative to `motif/agent` (for example `devtools/cli.py: run: ...`).

Where to start for each kind of change, and how to add a standard block, is in the developer docs under "Developing in this repository" (저장소에서 개발하기).

<br>

## Reference

<details>
<summary><b>Package facts</b></summary>

<br>

- Import name: `motif.agent`
- Command: `motif-agent` (also `python -m motif.agent.devtools`)
- Requirements: Python 3.12 or later, Linux or macOS. `motif.agent.ext.fileio` uses POSIX-only modules.
- Required dependency: [motif-viewer](https://pypi.org/project/motif-viewer/) (`motif-viewer>=0.2,<0.3`)
- Types: ships `py.typed`

</details>

<a id="extras"></a>
<details>
<summary><b>Extras</b></summary>

<br>

Optional features are installed as extras, for example `motif-agent[sql,otel]`. Combine several with commas.

| Extra | Installs | Used by |
|---|---|---|
| `asymmetric` | `cryptography` | Ed25519 signing, `motif.agent.ext.asymmetric` |
| `otel` | `opentelemetry-api` | OpenTelemetry bridge, `motif.agent.ext.otel` |
| `otel-file` | `opentelemetry-api`, `opentelemetry-sdk` | Span file output, `span_file_provider` |
| `postgres` | `psycopg[binary]` | Shared effect journal, `motif.agent.ext.effects_postgres` |
| `mcp` | `mcp`, `jsonschema` | External MCP server tools, `motif.agent.ext.mcp` |
| `langchain` | `langchain-core` | LangChain extension, `motif.agent.ext.langchain` |
| `sql` | `sqlglot` (`>=30,<31`) | SQL blocks `text_to_sql` and `query_sql` |
| `openai` | `openai`, `httpx2` | OpenAI-compatible provider, `motif.agent.ext.providers.openai` |
| `openai-agents` | `openai-agents`, `httpx2` | OpenAI Agents SDK behind the HTTP seam, `motif.agent.bridge.transport_httpx` |
| `claude-agent-sdk` | `claude-agent-sdk`, `httpx2` | Claude Agent SDK tools and model proxy, `motif.agent.bridge.claude_agent` and `motif.agent.bridge.proxy` |
| `anthropic`, `gemini`, `mistral` | Each provider's SDK, `httpx2` | Provider SDK behind the HTTP seam, `motif.agent.bridge.transport_httpx` |
| `cohere`, `ollama` | Each provider's SDK, `httpx`, `httpx2` | Provider SDK behind the HTTP seam, `motif.agent.bridge.transport_httpx` |
| `bedrock` | `boto3` | Bedrock through boto3, `motif.agent.bridge.bedrock_boto` |
| `pymupdf`, `docling` | `pymupdf`, `docling` | Document parsing block `parse_document` |

The packages each extra installs and where they are used are listed in the installation section of the [developer docs](https://motif-agent.github.io/motif-doc).

</details>

<details>
<summary><b>CLI</b></summary>

<br>

```text
motif-agent manifest --app module:function [-o manifest.json]
motif-agent trace --audit audit.jsonl --run RUN_ID [--format json|mermaid]
motif-agent run --app module:function --agent NAME [--input JSON] [--run-id ID] [--replay DIR]
motif-agent run --app module:function --json [--run-id ID] [--replay DIR] < request.json
motif-agent dev --app module:function [--host 127.0.0.1] [--port 8000] [--allow-host HOST ...] [--replay DIR] [--timeout 300]
```

- `--app` names a function that returns an `AgentApp`. The module is also looked up in the current working directory.
- Exit codes: `0` success, `2` usage error, `1` failure. A release that is blocked is still a successful run and exits `0`. Failures are written to stderr as `devtools/cli.py: <command>: <exception type>: <message>`.
- `run` refuses a runtime whose posture is not development. It prints the decision, reason, content and diagnostic codes of a `ReleaseResult`, or the JSON value an agent returns, followed by the `run_id`. A report-only release adds a line `unenforced: <decision>`.
- `run --replay DIR` replaces every registered adapter with recordings from a `FileRecordVault` directory. A call with no recording fails instead of reaching a real model or tool.
- `trace` groups the audit events of one run by `operation_id`, marks a report-only release as `release.decided:<decision>[unenforced]`, and warns on stderr about unreadable lines.
- `run --json` reads `{"agent": NAME, "input": {...}}` from stdin and writes one JSON object to stdout: `run_id`, `status` (`ok` or `error`), `outcome`, `reason`, `output`, `diagnostics`, `trace_id` and `message`, the run endpoint contract of `motif.viewer.schema`. A released JSON value is parsed into `output`; other content stays text. Errors are answered in the same shape with the exit code of the text mode. What the agent prints goes to stderr.
- `dev` serves the viewer page through `motif.viewer.server`: `/manifest.json` is rebuilt with `motif-agent manifest` when a `.py` file changes, and `POST /run` hands each request to `motif-agent run --json` in a new process, one at a time, within `--timeout` seconds. It binds only loopback addresses, refuses a runtime whose posture is not development, and passes `--replay` to every run. The run endpoint checks `Host`, `Origin` and a token made at start.
- The manifest lists each agent's `inputs`: the parameters after the context argument that a run can pass by name.
- A static viewer page is built by `motif-viewer page`, from the [motif-viewer](https://github.com/motif-agent/motif-viewer) package.

</details>

<details>
<summary><b>Development and SECURE configurations</b></summary>

<br>

- `SecurityConfig()` is SECURE by default. It generates no keys or stores, and anything a feature needs but does not get is refused at configuration time with `SecurityConfigurationError`.
- `Runtime.development(models={name: function})` fills development defaults (`SecurityConfig.development()`, policy layer `development`) and calls `Runtime.local`. Model functions are registered on `(OperationKind.MODEL_CALL, name, MODEL_ACTION)`, and `adapters=` adds other routes. `require=` and `revisable=` set the development policy layer, `audit=` takes an audit sink, and `enforce=False` sets `allow_unenforced_release`.
- `SecurityConfig.allow_unenforced_release` releases values whose verification fell short and records the real decision with `enforced=false`. It is only permitted with the development posture and is reported as `release_enforcement: disabled`.
- `runtime.security_report()` reports every protection as `ACTIVE`, `NOT_DECLARED` or `DISABLED`. Any `DISABLED` entry makes `weakened` true.
- Runs are opened only with `async with runtime.run(external_id) as ctx:`. Using a `ctx` after its block has ended raises `RunNotActive`.

</details>

<details>
<summary><b>Tests and releases</b></summary>

<br>

- `tests/` covers the SDK and core hardening, the standard blocks, bridges, extensions, devtools, packaging and the README quick start.
- `.github/workflows/ci.yml` runs `uv sync --frozen` with `make quality` and with `make dist-check` on Python 3.12, 3.13 and 3.14 for every pull request and every push to `main`. A third job runs the integration tests of the examples repository when the `EXAMPLES_READ_TOKEN` secret is set, and is skipped otherwise.
- `.github/workflows/publish.yml` runs on `v*` tags. It checks that the tag matches the version in `pyproject.toml`, runs `make release-check` (`make quality` and `make dist-check`), checks that `dist/` holds only that version, then uploads to TestPyPI and PyPI with Trusted Publishing.
- The sdist contains `src/motif`, `tests`, `scripts`, `README.md`, `README.ko.md`, `LICENSE` and `pyproject.toml`. The wheel contains `motif/agent`.

</details>

<details>
<summary><b>Documentation</b></summary>

<br>

- [Developer docs (motif-doc)](https://motif-agent.github.io/motif-doc): usage, security configuration, standard blocks, SDK integrations, build and deployment
- [Structure viewer (motif-viewer)](https://github.com/motif-agent/motif-viewer)

</details>

<br>

## License

[Apache License 2.0](https://github.com/motif-agent/motif-agent/blob/main/LICENSE)

<br>

<div align="center">

<img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/logo.svg" alt="motif agent logo" width="56">

<p><b>Mediate every call. Release what passes.</b></p>

<p><sub>If motif agent helps you keep an agent in bounds, a star helps other developers find it.</sub></p>

<p>
<a href="https://github.com/motif-agent/motif-agent"><b>Star on GitHub</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://motif-agent.github.io/motif-doc">Documentation</a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-viewer">motif-viewer</a>
</p>

</div>
