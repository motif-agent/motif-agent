# Examples

Each example runs on its own with `motif-agent` installed: no API key, no database and no network. Run one from the repository root:

```bash
python examples/01_hello_motif.py
```

`tests/project/test_project_examples.py` runs every example and compares its output with the block under it here.

## [01_hello_motif.py](01_hello_motif.py): Hello Motif

First run: a local model answers, a check passes, and an empty answer is blocked.

Protected: The model call is authorized against the agent's declared route; the answer is released only after `answer.present` passes.

```text
release ok {'answer': 'refunds'}
block failed:answer.present None
```

## [02_verify_existing_answer.py](02_verify_existing_answer.py): Verify an existing answer

Put `OutputGate` in front of answers an existing service already produces, without changing that service.

Protected: Only the release decision. The existing service's own calls are not mediated.

```text
refunds released: Refunds are available for 30 days.
warranty withheld: block failed:answer.present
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
