# Motif

[한국어](https://github.com/motif-agent/motif-agent/blob/main/README.ko.md) · [Developer documentation](https://motif-agent.github.io/motif-doc/#getting-started)

Motif is a contract-based runtime for Python agents. It checks whether a model or tool call is allowed before dispatch and whether an agent’s proposed output meets policy before release. Your Python code still decides what to call, how to handle failures, and where to send a released result.

Use Motif when a service needs to answer two questions independently: **may this call run?** and **may this result leave the agent?** For example, an assistant can read a policy document through an authorized route and release its answer only after a verifier checks the cited passage against the supplied evidence.

## How it works

1. **Register calls.** A model, tool, or SDK adapter has a route. Calls through the run context or a configured bridge are checked against the runtime’s rules before the adapter runs.
2. **Declare checks.** A release policy names the verification dimensions a result must satisfy. Verifiers judge a snapshot of the candidate and the supplied evidence.
3. **Use the release decision.** `ctx.release` returns the decision and reason. Send the released value from your application. A withholding decision leaves the candidate out of the result.

## Quick start

Use Python 3.12 or later. Once v0.2.0 is available on PyPI, install it with pip.

```bash
python -m pip install motif-agent==0.2.0
```

Save this as `first_run.py` and run `python first_run.py`. The local model is a Python stand-in and needs no credentials. The verifier checks that the answer contains text.

```python
import asyncio
import json
from collections.abc import Sequence

from motif.agent.sdk import Runtime, Snapshot, Verdict, VerificationResult, verifier


async def local_model(request: dict) -> dict:
    return {"answer": request["topic"]}


@verifier("answer.present", verifier_id="nonempty")
def nonempty(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    answer = json.loads(subject.content)["answer"]
    return VerificationResult(Verdict.PASS if answer.strip() else Verdict.FAIL)


async def main() -> None:
    runtime = Runtime.development(
        models={"local": local_model},
        verifiers=[nonempty],
        require=["answer.present"],
    )
    try:
        async with runtime.run("first-run") as ctx:
            candidate = await ctx.model("local", {"topic": "refunds"})
            print((await ctx.release(candidate)).decision)
    finally:
        await runtime.aclose()


asyncio.run(main())
```

```text
release
```

Change `"refunds"` to `""` to see `block`. This run uses development posture. The [deployment guide](https://motif-agent.github.io/motif-doc/#quickstart) explains how to configure SECURE posture.

## Adopt Motif in existing code

### Check an output from existing code

Use `OutputGate` when the caller already has a candidate. Send the returned `result.value` only when `result.released` is true. Use `await gate.acheck(...)` inside an event loop.

```python
import json
from collections.abc import Sequence

from motif.agent.sdk import OutputGate, Snapshot, Verdict, VerificationResult, verifier


@verifier("answer.present", verifier_id="nonempty")
def nonempty(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    answer = json.loads(subject.content)["answer"]
    return VerificationResult(Verdict.PASS if answer.strip() else Verdict.FAIL)


gate = OutputGate(verifiers=[nonempty])
print(gate.check({"answer": "refunds"}).decision)
print(gate.check({"answer": ""}).decision)
```

```text
release
block
```

### Manage calls and run agents

Move calls that need runtime authorization to `Context` or a [configured SDK bridge](https://motif-agent.github.io/motif-doc/#a1/bridges). Use `App` to assemble agents, models, tools, and verifiers. This small CLI entry point shows app registration with no external service.

Save as `local_app.py` and run the command from its directory.

```python
from motif.agent.devtools import AgentApp
from motif.agent import App
from motif.agent.sdk import Context, ReleaseResult


def create_app() -> AgentApp:
    app = App.development(banner=False, summary=False, trace=False)

    @app.agent()
    async def greet(ctx: Context, name: str) -> ReleaseResult:
        return await ctx.release({"greeting": f"Hello, {name}"})

    return app.agent_app()
```

```bash
motif-agent run --app local_app:create_app --agent greet --input '{"name":"Ada"}'
```

## Guarantees and boundaries

Motif enforces policy for managed calls and checks the configured conditions on values submitted for release. Direct calls made by your Python code remain under application control. A passing verifier attests to the condition it implements. Withholding a response leaves any earlier tool effects in place.

The [runtime guide](https://motif-agent.github.io/motif-doc/#c1), [effect recovery guide](https://motif-agent.github.io/motif-doc/#c3), and [API reference](https://motif-agent.github.io/motif-doc/#d1) cover the contracts behind these decisions. [Standard recipes](https://github.com/motif-agent/motif-agent/blob/main/docs/recipes.md) show how to compose the reusable blocks.

## Development and contributing

Contributors need [uv](https://docs.astral.sh/uv/) and Make. Run `make quality` to lint, type-check, and test the runtime. Run `make build` to build the distribution. See the [change log](https://github.com/motif-agent/motif-agent/blob/main/CHANGELOG.md) for compatibility changes.

## License

[Apache 2.0](https://github.com/motif-agent/motif-agent/blob/main/LICENSE)
