# Examples

Each example runs on its own with `tystio-agent` installed: no API key, no database and no network. Run one from the repository root:

```bash
python examples/01_hello_tystio.py
```

`tests/project/test_project_examples.py` runs every example and compares its output with the block under it here.

## [01_hello_tystio.py](01_hello_tystio.py): Hello Tystio

First run: a local model answers, a check passes, and an empty answer is blocked.

Protected: The model call is authorized against the agent's declared route; the answer is released only after `answer.present` passes.

```text
release ok {'answer': 'refunds'}
block failed:answer.present None
```

## [02_verify_existing_answer.py](02_verify_existing_answer.py): Verify an existing answer

Put `OutputGate` at the delivery boundary of an existing agent, without changing the agent. The agent passes the sources it retrieved as evidence: a quoted answer is released, an answer the sources contradict is blocked, and an answer without sources is withheld as unknown.

Protected: Only the release decision. Everything the agent does before delivery, such as drafting the answer and writing ticket notes, is not mediated and happens whatever the gate decides. Removing the gate means delivering `answer` directly again.

```text
refunds released: Refunds are available for 30 days.
shipping withheld: block failed:answer.quoted
warranty withheld: abstain unknown:answer.quoted
ticket notes written before the gate: ['refunds', 'shipping', 'warranty']
```

## [03_grounded_answer.py](03_grounded_answer.py): Grounded answer

Release a quote only when the sources contain it; an answer without support is withheld.

Protected: The release decision, judged against the evidence passed to `ctx.release`.

```text
'within 30 days': release ok
'within 90 days': block failed:answer.quoted
```

## [04_controlled_tool_execution.py](04_controlled_tool_execution.py): Controlled tool execution

The agent declares the one tool route it may call. A call outside it is denied before the tool runs.

Protected: Tool calls made through `ctx.call`. A tool your code calls directly is not mediated.

```text
read confirmed
delete denied: node_scope
tickets deleted by the tool: []
```

## [05_uncertain_payment.py](05_uncertain_payment.py): Uncertain payment recovery

A charge times out after the provider applied it. The journal records it as `unknown`, refuses a second charge with the same key, and an operator records the verified outcome.

Protected: Duplicate execution of a recorded effect key. The in-memory journal of the development posture is lost when the process exits; use a durable journal in production.

```text
first attempt: charge unknown
second attempt: refused: this payment is already recorded
provider charges: [('P-7', 1200)]
operator resolution: confirmed
```

## [06_runtime_without_app.py](06_runtime_without_app.py): Runtime without an app

An existing request handler keeps its own lifecycle and opens a `Runtime` run per request, without `App`. Inside the run, the agent's model call is mediated and its undeclared ticket delete is denied before the tool runs. Closing the runtime refuses new runs.

Protected: Calls made through `ctx` inside `runtime.run`. The handler's direct `lookup_customer` call is not mediated.

```text
req-1: acme: ticket T-1 is waiting on the customer
req-2 denied: node_scope
tickets deleted by the tool: []
customer lookups outside Tystio: ['T-1', 'T-2']
req-3 after close: refused
```

## Browser examples

Two pages under [browser/](browser/) run Tystio in the browser with Pyodide. A visitor picks who answers: Claude on the visitor's own Claude account, or a rule engine that needs no account. Either way, the release gate recomputes the answer from the rule data and shows only what passes. Demo switches damage the answer on purpose to show the gate blocking it.

| Page | Try it | What it checks |
|---|---|---|
| [flight_claim](browser/flight_claim/README.md) | [Flight delay compensation](https://claude.ai/artifact/ReFBBVJLxV1iggpmSYH5mZ) (English) | EU261 and UK261 compensation for a delayed, cancelled or overbooked flight: the regulation quote, the recomputed amount, and a claim letter that must state the released amount |
| [yearend](browser/yearend/README.md) | [연말정산 공제 찾기](https://claude.ai/artifact/LvgHQ8N1pLjkkb7oHTVwZr) (Korean) | Korean year-end tax deductions (rent, medical, pension, dependents) for tax year 2025: each finding's statute quote, its recomputed amount, and no resident registration number in what is shown |

Each example's README describes its checks, demo switches, expected results and files. Each page links back to its code here.

`python scripts/build_browser_examples.py` writes each page's files for this release into `dist/browser/<page>/`: the page, the app code, the rule data, the manifest, the agent viewer and the Tystio source. Pyodide 0.27.7 is served next to them under `pyodide/` and is not built. `tests/project/test_project_browser_examples.py` runs both apps on the rule engine, including every demo switch.

The pages are prototypes, not legal or tax advice. The year-end statute texts are summaries that have not yet been checked against the official text.
