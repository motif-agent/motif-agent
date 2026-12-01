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
- **Nothing leaves without the checks its policy requires.** `ctx.release` looks at the value actually being released. If a required verification is missing, it is run then, and if the value changed after it was verified, it is verified again. A failed or unknown verdict blocks the value.
- **A release is bound to its evidence.** `ctx.release(value, evidence=...)` accepts a pass only from a check of that exact evidence list (same items in the same order); any other list, including one with an item added, removed or moved, runs the verifier again with the release's evidence. A failed or unknown verdict for the value under earlier evidence still blocks it. `ctx.release(value)` without evidence is judged on every receipt for the value in this agent call, so call `ctx.verify(dimension, value, evidence=...)` first or pass the evidence to the release; verifications that the release itself runs then get no evidence. A verifier that does not read evidence can say so with `@verifier(..., uses_evidence=False)`: it is never given evidence, and its receipt stands for any evidence. A verifier that does not say so is treated as reading evidence.
- **Verification runs in parallel within limits.** The verifiers a release or `ctx.verify` has to run are started together: a check that never waits finishes on the spot, and checks that wait on a model or service overlap, at most `max_parallel_verifications` (8) per release and `max_verifications_in_flight` (64) across the runtime per event loop, set through `RuntimeLimits`. A verification over the runtime bound waits its turn instead of failing. Every required verifier still runs, and a verifier that raises or times out counts as `unknown`.
- **Tool side effects are journaled.** `ctx.call` records each effect before it is dispatched, so an outcome that was never confirmed is reported as unknown instead of silently retried.
- **Every decision leaves an audit event.** Runs, operations, verifications and release decisions are written as events with reason codes, without prompts, payloads or model output. The OpenTelemetry bridge is separate: functions wrapped in `observe` record their arguments and return values only when you opt in, and mediated call bodies are recorded with `record_calls=True`. Recorded bodies are decoded before your `redact` runs; a body that is not text, a header outside a small allowlist and a credential query value are never recorded, and a failing `redact` leaves `[withheld: redaction failed]` instead of the original.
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
<sub>JSON Lines and SQLite audit sinks, a local-first outbox, and an OpenTelemetry bridge. Audit events carry reason codes and IDs, not prompts or payloads. Spans carry bodies only on request: `observe(capture_input=True, capture_output=True)` or a bridge context whose `capture_bodies` is not False, and `record_calls=True` for mediated call bodies, always decoded and redacted first.</sub>

</td>
<td valign="top">

**Secure by default, development on request**<br>
<sub>`SecurityConfig()` is SECURE and refuses to start without what it needs. `Runtime.development(...)` relaxes that for local work, and `security_report()` says exactly what is active, not declared or disabled.</sub>

</td>
</tr>
<tr>
<td valign="top">

**26 standard blocks**<br>
<sub>`classify`, `extract`, `retrieve`, `rerank`, `chunk`, `pack_context`, `answer`, `text_to_sql`, `query_sql`, `guardrail`, `mask_pii`, `structured_output` and more, with paired verifiers, provider contracts for models, search, master data and SQL that providers can `probe`, and `json_value` to hand block results to `ctx.verify` and `ctx.release`. Wrap any text-in, text-out LLM function with `chat_model` and every model block sends its own instruction and response JSON Schema.</sub>

</td>
<td valign="top">

**Bring the stack you already use**<br>
<sub>`motif.agent.bridge` mediates provider SDKs at the HTTP, function and process boundary, including Claude Agent SDK tools. Extensions cover LangChain models and tools (also inside LangGraph graphs), MCP servers and an OpenAI-compatible provider.</sub>

</td>
</tr>
<tr>
<td valign="top">

**Developer tools**<br>
<sub>`motif-agent run` tries an agent once in the development posture, `trace` prints a run's OpenTelemetry span tree, `manifest` writes the structure for the motif viewer, and `dev` serves that viewer with a run button. `--replay` reruns from recordings.</sub>

</td>
<td valign="top">

**Static check before running**<br>
<sub>`motif.agent.ext.analysis.analyzer` reads an agent's calls and reports unregistered routes, missing releases and unawaited calls, and states the assumptions it made.</sub>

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
from motif.agent.ext.audit.jsonl import JsonlAuditSink
from motif.agent.ext.integrations.otel import OtelBridge, span_file_provider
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
    bridge = OtelBridge(span_file_provider("spans.jsonl"), capture_bodies=False)
    runtime = Runtime.development(
        adapters={ANSWER_ROUTE: answer_model},
        registered=[search_documents],
        agents=[support_agent],
        verifiers=[sources_cited],
        audit=JsonlAuditSink("audit.jsonl"),
        observers=[bridge],
    )
    return AgentApp(
        runtime=runtime,
        agents=[support_agent],
        audit_path="audit.jsonl",
        span_path="spans.jsonl",
    )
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
view the run: motif-agent trace --spans spans.jsonl --run run-1
```

```bash
motif-agent run --app support_app:app --agent support_agent --input '{"question": "Do you sell gift cards?"}' --run-id run-2
```

```text
decision: block
reason: failed:answer.sources_cited
diagnostic: sources_missing
run_id: run-2
view the run: motif-agent trace --spans spans.jsonl --run run-2
```

The second question finds no source, the verifier fails, and the gate blocks the answer. The last line suggests the `trace --spans` command for the run. `run` works only when the runtime posture is development. The example app writes the audit log for the record and the spans for the trace; the spans come from `OtelBridge` and `span_file_provider`, which need `pip install 'motif-agent[otel-file]'`.

### See a run as an OpenTelemetry span tree

```bash
motif-agent trace --spans spans.jsonl --run run-2 --format tree
```

```text
run run-2 [ERROR block]
`-- agent.invoke support_app.support_agent [OK]
      * release.decided: decision=block reason_code=failed:answer.sources_cited required_dimensions=answer.sources_cited
    |-- agent.block support_app.retrieve [OK]
    |   `-- agent.operation tool_call:documents.search [OK]
    |-- agent.block support_app.draft [OK]
    |   `-- agent.operation model_call:answer-model.complete [OK]
    `-- agent.verification answer.sources_cited [ERROR sources_missing] verifier_id=sources-cited decision=fail diagnostic_codes=sources_missing
```

The run span is the root. The agent call (`agent.invoke`), its blocks (`agent.block`), their model and tool calls (`agent.operation`) and each verification (`agent.verification`) hang below it by `parent_operation_id`. The release decision is a `release.decided` event on the agent span with `decision`, `reason_code` and `required_dimensions`, and a blocked run ends with status `ERROR`. A delegated run (`agent.delegate`) is shown under its delegate span and is linked to it by a span link and `motif.parent_run`. The status description holds reason codes only, never message text, and the example passes `capture_bodies=False` so no input or output bodies are recorded. `--format mermaid` draws the same tree as a flowchart with failed spans marked, and the default `--format json` prints it as JSON.

`trace` uses the spans first and falls back to the audit log when there are none (no span file, for example without `opentelemetry-sdk`, or no spans for that run). The audit log carries the same `parent_operation_id` tree, so the fallback prints the same tree, mermaid and json forms and says so on stderr: `devtools/cli.py: trace: no spans for run <id> in <path>; rebuilt from the audit log <path>`. Without `--spans` and `--audit` it looks for `spans.jsonl` and `audit.jsonl` in the current directory and then in `.motif/`. `trace --audit` alone reads the audit log directly, in the older operation-grouped json and mermaid forms, and also supports `--format tree`.

A run id can be run more than once, for example after a restart or on a retry. Every audit event carries the `run_identity` of its execution (start time, run id and a sequence number), and `trace` does not merge two executions into one tree. It lists them on stderr and exits `2`:

```text
devtools/cli.py: trace: run 'run-2' has 2 executions in the span file spans.jsonl; choose one with --execution <number or run_identity>
  1  20260101T000000.000000Z_run-2_1  started 2026-03-01T09:00:00.120431Z
  2  20260101T000000.000000Z_run-2_1#2  started 2026-03-01T09:05:12.480772Z
```

The example app uses `Runtime.development`, whose clock is fixed, so both executions have the same `run_identity` text and the later one is listed with `#2`; with `App.development()` or a SECURE runtime the text holds the real start time. Pick one with `--execution 2` or `--execution <run_identity>`. With one execution the output is the same as before, with or without the option. An audit log written before `run_identity` existed is read as one execution.

To send the same spans to a backend instead, pass a `TracerProvider` (for example one with an OTLP exporter) to `OtelBridge`, or `App.development(trace=provider)`.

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

from motif.agent.core.mediation.kernel import MediationDenied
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
- the principal of each caller: a SECURE run refuses the default principal, so pass `principal=PrincipalContext(...)` to `app.arun`, `runtime.run`, `ExecutionRequest` or `OutputGate.check`. `motif.agent.ext.integrations.fastapi.install` refuses a SECURE runtime without `principal=`, a function that builds the principal of each request. The development posture keeps the default principal.

The [developer docs](https://motif-agent.github.io/motif-doc) describe what each feature requires.

### Check an agent before it runs

```python
from motif.agent.ext.analysis.analyzer import check
from motif.agent.ext.analysis.facts import facts_of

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

### Declare agent calls and delegation on an `App`

`App.agent` (and `Module.agent`) takes the same two declarations as the SDK `agent` decorator: `calls_agents` names the agents this agent may call directly with `ctx`, and `delegates_to` names the agents it may hand work to with `ctx.delegate`.

```python
from motif.agent import App
from motif.agent.sdk import Context, ReleaseResult

app = App.development(banner=False, summary=False)


@app.agent
async def summarize(ctx: Context, text: str) -> ReleaseResult:
    return await ctx.release({"summary": text[:20]})


@app.agent
async def translate(ctx: Context, text: str) -> str:
    return text.upper()


@app.agent(calls_agents=[translate], delegates_to=[summarize])
async def lead(ctx: Context, text: str) -> ReleaseResult:
    loud = await translate(ctx, text)
    summary = await ctx.delegate(summarize, loud)
    return await ctx.release({"lead": summary.value["summary"]})


result = app.run(lead, run_id="report-1", text="quarterly numbers are up")
print(result.decision, result.value)
```

```text
release {'lead': 'QUARTERLY NUMBERS AR'}
```

- Without `calls_agents` an agent may call any agent. With it, a call to an agent that is not listed is denied with `agent_not_declared`. Cycles and the depth limit are checked either way.
- `ctx.delegate` is denied with `delegation_not_declared` unless the target is listed in `delegates_to`. A delegation opens a child run under the same principal. Its run id is `<parent>~<name>.<N>`, the parent records it as an `agent.delegate` unit (`unit=delegate` in the audit log), and the child's `run.started` carries `parent_run`. A run id you pass yourself must not contain `~`.
- A delegated agent stays within the `calls` of the agents and blocks above it, as a directly called agent does. It starts with the information-flow label of the parent run, and what it reads is added to the parent's label when it returns, so data cannot reach a destination by passing through a delegation.
- Do not call `app.arun(...)` or `app.run(...)` from inside an agent. A run started that way would not be linked to its parent, would run as the default principal and would skip the cycle, depth and `calls_agents` checks, so it is refused with `SdkError`: `app/application.py: arun: run '<id>' is already in progress in this flow ...; call the agent directly with ctx, or use ctx.delegate`. This also holds inside a run opened with `runtime.run(...)`, for example a FastAPI request using `motif_context`. Independent runs in separate tasks, such as `asyncio.gather(app.arun(a), app.arun(b))` outside any run, are fine.
- A run closes the provider HTTP clients it opened (`app.http(name).client(ctx)`) when it ends, whether it was started with `app.arun`, `runtime.run` or `motif_context`, and whether it failed or not.

### Effect ids and tool keys

Every tool call is recorded in the effect journal under an effect id, and a second call with the same effect id is not executed again. A registered tool builds the id from its `key`:

| `key_scope` | Effect id prefix | The same key means the same effect |
|---|---|---|
| `"global"` | `g:` | everywhere one journal reaches |
| `"run"` (default with a `key`) | `r:` | inside one run |
| `"call"` | `c:` | never: every call is its own effect and no key is given |
| `"explicit"` | none | the caller passes `effect_id=` itself |

- The key value goes into the effect id as a hash, so user input does not end up in the audit log or in spans.
- Effect ids written by an earlier version have another format. After an upgrade, an effect recorded under the old id is not recognized as the same effect.
- A hash hides the value, not the choice: when a key has few possible values (a yes/no flag, a small enumeration), anyone who sees the effect id can find the value by trying the candidates. Do not treat a hashed key as secret.
- `key_scope="call"` gives each call an id you can look up in the journal and the audit log. It does not prevent a duplicate: a retry is a new effect.
- A tool declared with `key="query"` runs once per run for each query; calling it again with the same key in the same run raises `EffectIdConflict`. For a side-effect-free lookup that may repeat, declare `key_scope="call"` instead of a key. The conflict message for a run-scoped (`r:`) id says so; the message for a `"global"` key does not, because that advice is wrong for a tool with side effects.
- An `effect_id=` you pass yourself must not start with a reserved prefix (`g:`, `r:`, `c:`).
- When an effect ends with an unknown outcome (`ToolOutcomeUnconfirmed`), the tool may have run. Do not retry it under a different key: that runs it a second time. See [Handle a failed effect](#handle-a-failed-effect). An effect whose result the journal could not record after the tool was dispatched is reported the same way: its record stays `dispatched`, and recovery turns it into `unknown`.
- The SECURE posture of `App` refuses a tool without `key=...`, `key_scope="explicit"` or `key_scope="call"`.
- A conflict on an effect id (`EffectIdConflict`) is a `409` in the FastAPI extension, with `effect_id`, `state`, `certainty` and `retry_safe` in the body.

### Handle a failed effect

Every exception about a tool effect is an `EffectError` (`ToolOutcomeUnconfirmed`, `EffectIdConflict`, and an `AuditWriteFailed` raised after an effect) or a `JournalUnavailable`, and each carries the same facts: `effect_id`, `state`, `certainty` and `retry_safe`. Decide the next step from `certainty`, never from the exception type alone:

| `certainty` | What happened | Next step |
|---|---|---|
| `not_executed` | It did not run (`retry_safe` is true) | Retry; the same key is accepted again |
| `failed` | It did not take effect: a refusal before dispatch, `DefinitelyNotExecuted`, or a lookup that found nothing | `await ctx.retry(...)` with the same arguments |
| `confirmed` | It ran | Do not retry |
| `in_progress` | Another call holds it right now | Wait, then read the state again |
| `unknown` | It may have run | Check the system the tool wrote to, then `await runtime.resolve_effect(effect_id, "confirmed" / "failed" / "human_review", operator=...)`; with `RecoveryMode.IDEMPOTENT_KEY`, `ctx.retry(...)` resends under the same key after the dispatch deadline |

- A tool that knows it did not send anything raises `DefinitelyNotExecuted`; every other exception from a tool is treated as "may have run". The original exception is kept as `__cause__` for your logs; messages and HTTP bodies never include its text.
- `effect_fields(error)` returns those facts as a JSON-ready dict for your own HTTP handlers, CLIs and log formatters. The FastAPI extension uses it: an outcome that may have run is a `502` without `Retry-After`; only a failure that proves nothing ran is a `503` with `Retry-After`.
- `resolve_effect` records an operator decision and audits it; it runs nothing and grants no approval. It only accepts an `unknown` effect.
- A retry never changes the effect id, so an adapter on an `IDEMPOTENT_KEY` route sends the same `operation.effect_id` to the remote API every time. Motif cannot make a remote call happen exactly once by itself: that needs the remote side to deduplicate by that key, or a status lookup.

### Run in production (SECURE)

Everything the SECURE posture needs is importable from `motif.agent.app` (Ed25519 needs `motif-agent[asymmetric]`, `PostgresEffectJournal` needs `motif-agent[postgres]`):

```python
from datetime import UTC, datetime, timedelta

from motif.agent.app import (
    App, Ed25519Signer, Ed25519Verifier, FileEffectJournal, JsonlAuditSink, Permission,
    PolicyBundle, PolicyHolder, PolicyLayer, PrincipalRef, SigningKeys, StaticDirectory,
    require_secure_posture, seal,
)
from motif.agent.sdk import MODEL_ACTION

# policy_key and receipt_key: Ed25519 keys from your secret store (private_key_from_pem).
policy = PolicyHolder(Ed25519Verifier("policy", policy_key.public_key()))
now = datetime.now(UTC)
layer = PolicyLayer("prod", required_dimensions=frozenset({"answer.safe"}))
bundle = PolicyBundle("prod", 1, now, now + timedelta(days=1), now + timedelta(days=7), (layer,))
policy.offer(seal(Ed25519Signer("policy", policy_key), bundle))
held = frozenset({Permission("chat-model", MODEL_ACTION)})
service, agent = PrincipalRef("service", "api"), PrincipalRef("agent", "assistant")
app = App.secure(
    policy=policy,
    principals=StaticDirectory(tenants={"acme": {service: held, agent: held}}),
    keys=SigningKeys(Ed25519Signer("receipt", receipt_key), Ed25519Verifier("receipt", receipt_key.public_key())),
    audit=JsonlAuditSink("audit.jsonl"),
    journal=FileEffectJournal("effects.journal"),
)
# ... register models, checks and agents, then at startup:
require_secure_posture(app)  # raises unless the posture is SECURE and nothing is weakened
```

- The policy bundle is signed by a key that the running service should not need; sign bundles where you author them and ship the signed bundle. Offering the bundle that is already active is a no-op, so a restart can offer it again.
- `PolicyHolder.offer` refuses a bundle that names a dimension no bound runtime has a verifier for (`BundleRejection.INVALID_POLICY`, naming the dimension); the previous bundle stays active.
- `StaticDirectory(tenants={...})` isolates tenants: a principal holds only the grants listed under the tenant of the request, plus those under `SHARED_TENANT`. `StaticDirectory(grants)` and a directory without `permissions_for(ref, tenant_id)` apply the same grants in every tenant, which suits a single-tenant deployment only; `security_report()` says which one is in use.
- `MOTIF_ENV=production` refuses a development runtime; `require_secure_posture(app)` refuses one whatever the environment says.

### Policy scope

`policy_scope` decides which requirements a release is checked against.

- The default is `"agent"`: each agent's release is checked against its own `requires` (plus the static policy layers). With a `policy_holder` the default is `"union"`: the signed bundle defines one release policy for every agent, and `"agent"` is refused.
- In the `"agent"` scope an agent verifies only its own `requires`. A dimension that only another agent requires does not hold up this agent's release.
- When an agent that has `requires` returns the released result of an agent it called or delegated to, that value is checked again against the returning agent's own policy. The inner release does not carry over. This applies to a `ReleaseResult` returned directly or inside a list, tuple or dict. A plain value taken out of it (`result.value`) is not checked, so return the `ReleaseResult` or call `ctx.release` yourself. The second check has no evidence: when a required verifier needs evidence, call `ctx.release(value, evidence=...)` in the returning agent.
- `require_released_returns=True` (off by default) refuses that plain value: an agent that has `requires` may then return only `None`, a `ReleaseResult` that `ctx.release` decided in this agent call (in the `"union"` scope: in this run), or a list, tuple or dict holding only those. Anything else raises `UnreleasedReturn` (an `SdkError`) and the agent's `block.failed` audit event carries the reason code `UnreleasedReturn`. Set it with `Runtime.local(require_released_returns=True)`, `Runtime.development(...)` or `App(..., runtime_options={"require_released_returns": True})`.
- A receipt is reused for the same subject. For a verifier that needs evidence, it is reused only when the evidence is the same too.
- Set it with `Runtime.local(policy_scope=...)`, `Runtime.development(policy_scope=...)` or `App(..., runtime_options={"policy_scope": ...})`.

### Deploy with several workers or replicas

The kernel keeps its state in the process. What is shared between workers is what you put in a shared store.

| Effect journal | Use it for |
|---|---|
| In memory (the development default) | One process. Every worker has its own journal, so the same key runs once per worker. |
| `FileEffectJournal` | One writer. A second process that opens the same file gets `JournalLocked`. |
| `PostgresEffectJournal` | Several workers or replicas. |

- A `"global"` key is global to one journal. With an in-memory journal that is one process, and `motif-agent check` prints a warning when an app combines an in-memory journal with a `key_scope="global"` tool.
- `RunIdActive`, the limit on open runs (`max_open_runs`) and the limit on outstanding permits apply per process. Two workers can run the same run id at the same time; use a shared journal and `"global"` keys for what must not happen twice.
- The approval ledger and suspended runs live in process memory. Route the follow-up request (the approval, the resume or `abandon_suspended`) to the process that holds them, for example with sticky routing.
- `PostgresEffectJournal(owner_id=...)` must be unique per replica. The default is generated for each process; if you set it, do not share one value between replicas.
- With a fork-based server such as `gunicorn --preload` the runtime is built before the fork. The asynchronous audit sinks, the SQLite audit sink, the Postgres journal and the run sequence domain reset their state in each child. A child refuses to start a run on an in-memory journal or a `FileEffectJournal` that was created before the fork (`JournalUnavailable`, before any model or tool call): build the runtime in each worker, or use a shared journal.
- `PostgresEffectJournal.unfinished()` lists only effects whose lease has ended (30 seconds by default), so a process that restarts cannot recover the effects of the process before it right away. Call `recover_interrupted()` again after the lease time, or on a schedule. It recovers unfinished effects even when no run is marked running, and it does not mark a run that is still executing in this process as interrupted. Several replicas may recover at the same time; an effect another replica closed first is skipped.
- `PostgresEffectJournal` records a dispatch deadline when an effect is dispatched (`max_dispatch_seconds`, `lease_seconds` by default). The call must finish within that time or it ends `unknown`, and an effect whose deadline passed before the adapter was called is not sent (`failed`). Another replica recovers a dispatched effect only after both its lease and its deadline have passed, an `IDEMPOTENT_KEY` retry waits for the deadline (`RetryNotSafe`), and a `STATUS_LOOKUP` that finds nothing settles as `failed` only after it. A late request that the remote side receives after the deadline cannot be stopped here: an adapter on an `IDEMPOTENT_KEY` route should send `operation.effect_id` as the idempotency key of the remote API, and a tool whose API has no idempotency key should use `RecoveryMode.NONE`, which sends unknown outcomes to human review.
- After an upgrade, run `create_schema(dsn)` once: it adds the `dispatch_deadline` column (`ADD COLUMN IF NOT EXISTS`). Until then the journal fails closed with `JournalUnavailable` naming the fix. Rows written before keep the lease rule, and the guarantee holds once every replica runs the new version.
- `await runtime.aclose()` closes the audit sink and the effect journal the runtime was given and refuses later runs (`RuntimeClosed`, `503` with `Retry-After` in the FastAPI extension). Pass `drain_seconds=` to refuse new runs at once, give the runs in progress that long to finish and only then close the journal and the audit sink. `await app.aclose(drain_seconds=...)` does the same and then closes the connection pools that the app created for its providers; a transport you pass with `app.provider(..., transport=...)` stays yours and is never closed. The FastAPI extension calls it when the server shuts down.
- `await runtime.health()` reads the journal once and the audit sink's state; route no traffic to a runtime whose `RuntimeHealth.ready` is False. `motif-agent check --live` does the same from the command line and exits with `5` when the stores are not ready; without `--live` the check covers the declared configuration only.
- `PostgresEffectJournal` sets `lock_timeout` and `statement_timeout` on its connection to the lease renewal interval (a third of `lease_seconds` by default). A statement blocked by another session fails with `JournalUnavailable` instead of holding up the writes and the lease renewal. A transition that fails to commit is no longer renewed, so another replica can recover the effect after its lease.
- `FileEffectJournal` groups concurrent writes into one chain record with one `fsync` and one anchor update (`max_batch`, 64 by default). The effect still runs only after its record is durable, and a write that is refused (an effect id that already has a record) fails alone. A batch record is a new record format: a library version before this one cannot open such a journal, so pass `max_batch=1` when an older version shares the file or you may roll back. A slow journal of your own gets the same treatment when it declares `blocking = True` and implements `write_many`.
- An in-memory journal drops the per-call records (`c:`) of a run when the run ends. Records under `g:` and `r:` exist to stop a repeat, so they stay for the life of the process; a long-running service should use a durable journal.
- `InMemoryJournal(max_settled=N)` bounds that growth: when more than `N` records are settled (`confirmed`, `failed` or `abandoned`), the ones settled longest ago are dropped. Records that are in progress, `unknown` or `human_review` are never dropped. A dropped effect id can be begun again, so duplicate protection for it ends; choose `N` larger than the number of effects that must stay protected, or use a durable journal. The default (`None`) keeps everything, and the cap does not apply to `FileEffectJournal`. Pass it with `App.development(journal=InMemoryJournal(max_settled=N))`.
- `App.development()` uses the real clock, so permits (30 seconds) and receipts (5 minutes) expire as they would in production. Pass `runtime_options={"clock": ...}` to control time in a test.
- With `MOTIF_ENV=production`, every runtime in the DEVELOPMENT posture is refused when it is built (`SecurityConfigurationError`; `PostureRefused` from `App.development()`): `App.development()`, `Runtime.development()`, `Runtime.local(security=SecurityConfig.development())` and an `OutputGate` without `runtime=`. In production, build a SECURE runtime and pass it as `OutputGate(runtime=...)`. The variable is the only signal: a production deployment that does not set it is not detected, so set it in the deployment itself.
- A run id whose run is suspended is refused with `RunIdActive` (`409` in the FastAPI extension) until the run is resumed through its backend or released with `runtime.abandon_suspended(run_id)`.

<br>

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture-dark.svg">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture.svg" alt="Architecture: a plain async agent calls ctx.invoke, ctx.call, ctx.verify and ctx.release. Calls pass the mediation kernel (route registry, policy layers or a signed bundle, permits and approvals, effect journal). Verifiers issue receipts with pass, fail, unknown or not_applicable. The release gate returns release, block, revise, abstain or human_review. Every step is written to the audit log. Below are the packages core, sdk, blocks, bridge, ext and devtools, and the one required dependency motif.viewer." width="100%">
</picture>

| Package | Responsibility |
|---|---|
| `motif.agent.core` | `mediation/`: kernel and permits, permissions, principals and delegation, approval ledger, environment, information labels. `assurance/`: receipts, the release gate, the assurance registry. `policy/`: policy layers, signed bundles and their state log. `runs/`: run identity and lifecycle, fork and offload support. At the top: audit events, value digests, the effect journal contract and signing. |
| `motif.agent.sdk` | Public API, imported from `motif.agent.sdk`: `Runtime`, `Context`, `OutputGate`, `SecurityConfig` and `SecurityReport`, the `agent` / `block` / `register` / `verifier` decorators, audit contracts, backends and `VerifiedStream`. Inside: `execution/` (runtime, context, backends), `agents/` (decorators, nodes, delegation, tool keys), `release/` (verification, gate, streaming), `security/`, `audit/`. |
| `motif.agent.blocks` | 26 standard blocks, one folder each, with paired verifiers, provider contracts in `repository`, the citation rules shared by `answer` and `CitationVerifier`, and `json_value`. |
| `motif.agent.recipes` | Standard recipes built only from blocks and `ctx`: grounded RAG, hybrid search, document extraction and comparison, summarization, slot filling, safe text-to-SQL, controlled tool execution and iterative refinement. See the [recipe guide](https://github.com/motif-agent/motif-agent/blob/main/docs/recipes.md). |
| `motif.agent.bridge` | Seams that put provider SDKs and external processes behind the kernel: HTTP transport, model proxy, Claude Agent SDK tools, request rule sets. |
| `motif.agent.ext` | Extensions: `audit/` (JSONL, SQLite, outbox and asynchronous sinks), `storage/` (file and Postgres effect journals, chain and state logs), `replay/` (record and replay, replay guard), `analysis/` (the static analyzer), `integrations/` (FastAPI, LangChain, MCP, OpenTelemetry, the OpenAI-compatible provider), `trust/` (Ed25519 signing, approval and delegation issuers, human review). |
| `motif.agent.devtools` | `AgentApp`, the manifest builder, slot compatibility checks, the span-tree `trace` reader and the `motif-agent` CLI. It takes no part in enforcement. |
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
- [x] 26 standard blocks with paired verifiers
- [x] Bridges for provider SDKs, LangChain (also inside LangGraph graphs), MCP
- [x] `motif-agent manifest`, `trace`, `run` and `dev`, and the static analyzer
- [x] CI on Python 3.12, 3.13 and 3.14, and a tag-triggered publish workflow

**Limits**

- Values that are verified or released, evidence, and model requests and responses must be JSON: keys are strings, and `NaN` or objects such as dates are refused (`OutputGate` takes `normalize=`).
- A receipt keeps at most 10 diagnostics of up to 200 characters per field, and audit events keep only the diagnostic codes.
- In the SECURE posture a failed audit write blocks the release with `audit_unavailable`. The run is suspended only when its closing event (`run.completed` or `run.failed`) could not be recorded (at most 1024 suspended runs, cleared with `abandon_suspended`). With `write_timeout`, an event still waiting in the queue when its timeout passes is withdrawn and never recorded; the one write already in progress may still reach the log after its caller got the error. A failing observer or trace link never stops a run: read the counts from `runtime.audit.observer_failures`, `runtime.audit.trace_link_failures` and `OtelBridge.failures`. The warning names only the types and is logged on the 1st, 2nd, 4th, 8th... failure. An outbox sink refuses new events once `max_pending_bytes` is reached, with the same result. The audit store is on the availability path.
- The asynchronous sinks wait at most 30 seconds for each write by default (`write_timeout`; pass `None` for no bound), and the JSONL sink waits at most 30 seconds for its file lock, so a stalled audit store ends as `audit_unavailable` instead of a hang. A `run.completed` or `run.failed` event that could not be recorded still reaches the observers with the attribute `audit.unrecorded=true`, so the run span is closed.
- The outbox delivers at least once: a crash between shipping and recording the offset ships the same events again, so the receiving side should drop duplicates by `event_id`.
- Outside a bridge's own context, for example in `loop.run_in_executor`, `observe` records nothing unless you set `capture_input=True` / `capture_output=True`; it then follows the strictest live `OtelBridge`: no bodies if any bridge has `capture_bodies=False`, and every bridge's `redact` applied.
- `OutputGate` returns a copy of the checked value in `GateResult.value`, or the released JSON value when the value changed during the check. A value that cannot be copied is returned as it is.
- `HumanReviewVerifier` accepts an approval only in a run of the same requester and tenant that asked for it (`human_review_principal_mismatch` otherwise).
- With a policy bundle, receipts carry the bundle version. A receipt issued under an earlier bundle is not trusted after the bundle changes; the release verifies again.
- Audit sinks are synchronous. The bundled sinks make each event durable on the calling thread: the JSONL and outbox sinks call `fsync`, and the SQLite sink writes with `synchronous=FULL`.
- To keep the event loop free, pass an asynchronous sink: `AsyncJsonlAuditSink`, `AsyncSqliteAuditSink` or `AsyncOutboxAuditSink` (`motif.agent.ext.audit.asynchronous`), or any object with `async def append`. One writer thread performs the same durable write, and the run awaits it before the next step, so a failed write still ends as `audit_unavailable` in the SECURE posture. Close it with `await sink.aclose()`. Under concurrent load the JSONL and SQLite writers group the events that are waiting at that moment into one write with one `fsync` (`max_batch`, 256 by default); the outbox sink writes one event at a time. Every caller wakes only after the batch that holds its event is durable. When a batch fails, every caller in it gets `AuditUnavailable`; an event that got the error may still be in the log, but an event that succeeded is always there. With an asynchronous sink the synchronous `ManagedEffect.recover` and `JournaledBackend.recover_interrupted` refuse to run; use `arecover` and `arecover_interrupted`.
- `VerifiedStream` buffers the whole output (1 MiB by default) and sends it only after the release; there is no token-by-token verified streaming. Every chunk it sends is valid UTF-8 on its own.
- The kernel, open runs and permits are local to one process, so runs and receipts are not shared between processes or hosts. See [Deploy with several workers or replicas](#deploy-with-several-workers-or-replicas).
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

- **One required dependency.** `[project] dependencies` is `motif-viewer` only, pinned by `tests/project/test_packaging.py`. Everything else is an extra.
- **One-way dependency.** `motif.agent` may import `motif.viewer`, never the reverse.
- **Shared namespace.** `motif` is a PEP 420 namespace package, so there is no `src/motif/__init__.py`.
- **One quick start.** `tests/project/test_quick_start.py` runs the quick start in `README.md` and `README.ko.md`, expects `release`, and checks that both are identical.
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
| `asymmetric` | `cryptography` | Ed25519 signing, `motif.agent.ext.trust.asymmetric` |
| `otel` | `opentelemetry-api` | OpenTelemetry bridge, `motif.agent.ext.integrations.otel` |
| `otel-file` | `opentelemetry-api`, `opentelemetry-sdk` | Span file output, `span_file_provider`, the default `spans.jsonl` of `App.development()` and `motif-agent trace --spans` input |
| `postgres` | `psycopg[binary]` | Shared effect journal, `motif.agent.ext.storage.postgres` |
| `mcp` | `mcp`, `jsonschema` | External MCP server tools, `motif.agent.ext.integrations.mcp` |
| `langchain` | `langchain-core` | LangChain extension, `motif.agent.ext.integrations.langchain` |
| `sql` | `sqlglot` (`>=30,<31`) | SQL blocks `text_to_sql` and `query_sql`, and the `safe_sql` recipe |
| `openai` | `openai`, `httpx2` | OpenAI-compatible provider, `motif.agent.ext.integrations.providers.openai` |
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
motif-agent trace --run RUN_ID [--spans spans.jsonl] [--audit audit.jsonl] [--execution N|RUN_IDENTITY] [--format json|mermaid|tree]
motif-agent run --app module:function --agent NAME [--input JSON] [--run-id ID] [--replay DIR] [--fail-on-block]
motif-agent run --app module:function --json [--run-id ID] [--replay DIR] < request.json
motif-agent dev --app module:function [--host 127.0.0.1] [--port 8000] [--allow-host HOST ...] [--replay DIR] [--timeout 300]
motif-agent check --app module:function [--posture secure|development] [--forbid-development] [--format text|json]
```

- `--app` names a function that returns an `AgentApp`. The module is also looked up in the current working directory.
- Exit codes: `0` success, `2` usage error, `1` failure, `3` a blocked release with `run --fail-on-block`, `4` a failed `check`. A release that is blocked is still a successful run and exits `0` unless `--fail-on-block` is given. Failures are written to stderr as `devtools/cli.py: <command>: <exception type>: <message>`.
- `run` refuses a runtime whose posture is not development. It prints the decision, reason, content and diagnostic codes of a `ReleaseResult`, or the JSON value an agent returns, followed by the `run_id`. A report-only release adds a line `unenforced: <decision>`.
- `run --replay DIR` replaces every registered adapter with recordings from a `FileRecordVault` directory. A call with no recording fails instead of reaching a real model or tool. A recording is matched by its route, its payload digest and its position among calls with that route and digest, counted when each call starts, so concurrent calls replay deterministically and two routes never answer for each other. Recordings written before format 2 carry no route and replay only for the one route named as `Replayer(legacy_route=...)`; `--replay` names it when the app has a single route.
- `run --fail-on-block` exits `3` when the emitted decision is not `release`. A report-only release is emitted as `release`, so it exits `0`, and a warning line on stderr names the decision enforcement would have given.
- `check` loads the app and prints `runtime.security_report()`: the posture, whether it is weakened, and every `DISABLED` or `NOT_DECLARED` protection with its detail (`--format json` prints the same as JSON). `--forbid-development` exits `4` when the posture is development. `--posture secure` exits `4` for a development runtime, listing the protections it lacks, and for a SECURE runtime that is weakened. `--posture development` only prints the report. A `warnings:` list (also `"warnings"` in the JSON and `warning:` lines on stderr) names combinations that do not fail the check, such as a `key_scope="global"` tool on an in-memory effect journal; warnings do not change the exit code.
- `trace --spans` rebuilds one run's span tree from a JSON Lines file written by `span_file_provider` (run, `agent.invoke`, `agent.block`, `agent.operation`, `agent.verification`, release decisions, `ERROR` status) and warns on stderr about unreadable lines. `--format tree` prints an indented tree, `mermaid` a flowchart and `json` the full records. With both `--spans` and `--audit` the spans win, and the audit log is used only when the span file is missing or has no spans for the run; the fallback prints a one-line notice on stderr and the same `json`, `mermaid` and `tree` shapes as the spans (agent calls as `agent.invoke`, delegations as `agent.delegate`, failed operations and verifications as `ERROR`). With neither, it looks for `spans.jsonl` and `audit.jsonl` in the current directory and `.motif/`, and exits `1` listing the paths if it finds none.
- `trace --execution` chooses one execution when the run id was run more than once: its number in the listed order or its `run_identity`. Without it, a run id with several executions exits `2` and lists them on stderr; this holds for the span file, the audit log and the fallback. In the span file a child run belongs to the execution whose span it hangs under or links to. Two executions whose `run_identity` text is the same (a fixed clock) are still listed separately, the later one with a `#2` suffix.
- `trace --audit` alone is not deprecated. It groups the audit events of one run by `operation_id` and marks a report-only release as `release.decided:<decision>[unenforced]` (`--format tree` prints the span-shaped tree).
- `App.development(...)` records spans to `spans.jsonl` beside the audit log by default (`trace=True`; a path, a `TracerProvider` or `None` change that) and `run` then suggests `trace --spans`. Without `opentelemetry-sdk` it prints `pip install 'motif-agent[otel-file]'` once on stderr, adds that `trace` can still show a run from the audit log, and goes on without spans. `App.secure(trace=provider)` takes a `TracerProvider` only.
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
- `Runtime.development(...)` keeps a virtual clock fixed at 2026-01-01 so tests are deterministic. `App.development()` uses the real clock unless `runtime_options={"clock": ...}` is given.

</details>

<details>
<summary><b>Tests and releases</b></summary>

<br>

- `tests/` covers the SDK and core hardening, the standard blocks, bridges, extensions, devtools, packaging and the README quick start.
- `.github/workflows/ci.yml` runs `uv sync --frozen` with `make quality` and with `make dist-check` on Python 3.12, 3.13 and 3.14 for every pull request and every push to `main`. A third job runs `tests/ext/test_ext_effects_postgres_live.py` against a `postgres:16` service container.
- `tests/ext/test_ext_effects_postgres_live.py` checks `PostgresEffectJournal` against a real database: records across connections, lease ownership, recovery after a lease ends, replicas recovering at once, a lost connection, and a row locked by another session. It runs only when `MOTIF_TEST_POSTGRES_DSN` names a database it may create schemas in, for example `MOTIF_TEST_POSTGRES_DSN=postgresql://postgres@localhost/postgres uv run pytest tests/ext/test_ext_effects_postgres_live.py`; each test uses its own schema and drops it afterwards.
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
