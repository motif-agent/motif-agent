<p align="right"><a href="https://github.com/motif-agent/motif-agent/blob/main/README.ko.md">한국어</a></p>

<p align="center">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/banner.svg" alt="Tystio — Mediate every call. Release what passes." width="100%">
</p>

# Tystio

A Python agent runtime that authorizes managed model and tool calls before they run and verifies results before your app sends them.

[![CI](https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/tystio-agent)](https://pypi.org/project/tystio-agent/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://pypi.org/project/tystio-agent/)
[![Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/motif-agent/motif-agent/blob/main/LICENSE)

[**Quick Start**](#quick-start) · [Developer docs](https://motif-agent.github.io/motif-agent/#getting-started) · [CLI demo](#cli-demo)

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture-dark.svg">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture.svg" alt="Tystio runtime: agent calls pass the mediation kernel and its permit before an adapter reaches a provider. Candidate results become receipts and the release gate releases or blocks them. The audit trail and effect journal record both paths." width="100%">
</picture>

## CLI demo

Release a sourced answer, block an unsupported one, then inspect the run.

<img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/demo.gif" alt="Earlier CLI recording showing a sourced answer released, an answer without a source blocked, and the blocked run inspected with trace and the viewer." width="100%">

## Quick Start

```bash
python -m pip install tystio-agent==0.4.0
```

This installs the core alone. Name the packs you use as extras: they come from the `tystio-packs`
distribution together with their third-party dependencies, for example `python -m pip install "tystio-agent[ko,pdf]==0.4.0"`,
or `[all]` for every pack (see [the pack reference](https://motif-agent.github.io/motif-agent/#pack-reference)). The governance packs (`privacy`,
`antimoneylaundering`) are decision aids, not legal advice: verify their results against the law
in force.

Save as `first_run.py` and run `python first_run.py`. No API key needed.

```python
import asyncio
import json
from collections.abc import Sequence

from tystio.agent.sdk import Runtime, Snapshot, Verdict, VerificationResult, verifier


async def draft_quote(request: dict) -> dict:
    return {"quote": "Refunds are available for 30 days."}


@verifier("quote.in_source", verifier_id="exact-quote")
def exact_quote(
    candidate: Snapshot, evidence: Sequence[Snapshot]
) -> VerificationResult:
    quote = json.loads(candidate.content)["quote"]
    found = any(quote in json.loads(source.content) for source in evidence)
    return VerificationResult(Verdict.PASS if quote and found else Verdict.FAIL)


async def main() -> None:
    runtime = Runtime.development(
        models={"draft": draft_quote},
        verifiers=[exact_quote],
        require=["quote.in_source"],
    )
    try:
        async with runtime.run("refund-policy") as ctx:
            draft = await ctx.model("draft", {"question": "What is the refund window?"})
            for source in ("Refunds are available for 30 days.", "All sales are final."):
                result = await ctx.release(draft, evidence=[source])
                print(result.decision.value, result.value)
    finally:
        await runtime.aclose()


asyncio.run(main())
```

```text
release {'quote': 'Refunds are available for 30 days.'}
block None
```

Same draft, different evidence. Tystio withholds the quote when the source doesn’t contain it.

## Add Tystio to your agent

Start with `OutputGate` for existing outputs. Use the run context or a configured SDK bridge for calls you want Tystio to authorize. Your app owns delivery and direct SDK calls. [Integration](https://motif-agent.github.io/motif-agent/#integration) · [Runtime boundaries](https://motif-agent.github.io/motif-agent/#architecture) · [Production setup](https://motif-agent.github.io/motif-agent/#production)

Six runnable examples need no API key or service: a first run, checking an existing agent's answers, withholding an answer its sources do not support, limiting which tools an agent may call, recovering a payment whose outcome is unknown, and mediating calls with `Runtime` inside a request handler you already have, without `App`. Supported frameworks and what each one mediates: [Supported frameworks](https://motif-agent.github.io/motif-agent/#integration/frameworks). See [examples/](https://github.com/motif-agent/motif-agent/blob/main/examples/README.md).

## Documentation

| If you want to | Read |
|---|---|
| Run Tystio for the first time | [Run your first agent](https://motif-agent.github.io/motif-agent/#getting-started), then [First Policy](https://motif-agent.github.io/motif-agent/#first-policy) and [First Verification](https://motif-agent.github.io/motif-agent/#first-verification) |
| Decide how much of Tystio to use | [Adopt Tystio step by step](https://motif-agent.github.io/motif-agent/#adoption) |
| Understand what Tystio decides and why | [Control model and tool calls](https://motif-agent.github.io/motif-agent/#mediation), [Verify and release results](https://motif-agent.github.io/motif-agent/#verification), [Policy, permissions and principals](https://motif-agent.github.io/motif-agent/#policy), [Runtime architecture](https://motif-agent.github.io/motif-agent/#architecture) |
| Add Tystio to an existing application or framework | [Integrate Tystio](https://motif-agent.github.io/motif-agent/#integration), [Connect a real model](https://motif-agent.github.io/motif-agent/#connect-model), [Supported frameworks](https://motif-agent.github.io/motif-agent/#integration/frameworks) |
| Run it in production | [Configure a production runtime](https://motif-agent.github.io/motif-agent/#production), [Record and recover tool effects](https://motif-agent.github.io/motif-agent/#effects), [Audit and trace executions](https://motif-agent.github.io/motif-agent/#audit) |
| Find out why something failed | [Troubleshoot a run](https://motif-agent.github.io/motif-agent/#troubleshooting), [Errors and recovery](https://motif-agent.github.io/motif-agent/#errors), [Command line](https://motif-agent.github.io/motif-agent/#cli) |
| Look up an exact signature | [Python API](https://motif-agent.github.io/motif-agent/#api), [Runtime settings and extras](https://motif-agent.github.io/motif-agent/#configuration), [Standard blocks](https://motif-agent.github.io/motif-agent/#blocks), [Packs](https://motif-agent.github.io/motif-agent/#packs) |
| Write your own verifier, rule, audit sink, journal or pack | [Extend Tystio](https://motif-agent.github.io/motif-agent/#extensions), [API stability](https://motif-agent.github.io/motif-agent/#stability) |
| Upgrade from `motif-agent` 0.2, the previous release on PyPI | [Upgrade to 0.4](https://motif-agent.github.io/motif-agent/#migration) |
| See why a design was chosen | [Architecture decision records](https://github.com/motif-agent/motif-agent/blob/main/docs/adr/README.md) |

## Get involved

[Star Tystio](https://github.com/motif-agent/motif-agent) · [Open an issue](https://github.com/motif-agent/motif-agent/issues) · [Changelog](https://github.com/motif-agent/motif-agent/blob/main/CHANGELOG.md)

Contributing code? Start with [CONTRIBUTING.md](https://github.com/motif-agent/motif-agent/blob/main/CONTRIBUTING.md) and run `make quality` before opening a pull request. Report vulnerabilities privately as described in [SECURITY.md](https://github.com/motif-agent/motif-agent/blob/main/SECURITY.md). Where the project is heading: [ROADMAP.md](https://github.com/motif-agent/motif-agent/blob/main/ROADMAP.md).
